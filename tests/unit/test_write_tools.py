import json
import sqlite3
from collections.abc import Iterator
from typing import Any

import pytest

from support_agent.db.connection import connect
from support_agent.db.seed import seed_database
from support_agent.tools.context import ToolContext
from support_agent.tools.write_tools import (
    cancel_order,
    create_support_ticket,
    escalate_to_human,
    initiate_refund,
)


@pytest.fixture
def ctx() -> Iterator[ToolContext]:
    conn = connect()
    seed_database(conn)
    yield ToolContext(conn=conn, authenticated_customer_id="C001")
    conn.close()


def scalar(ctx: ToolContext, sql: str, params: tuple[Any, ...] = ()) -> Any:
    return ctx.conn.execute(sql, params).fetchone()[0]


def audit_rows(ctx: ToolContext) -> list[dict[str, Any]]:
    rows = ctx.conn.execute("SELECT * FROM audit_log ORDER BY log_id").fetchall()
    out = []
    for row in rows:
        item = dict(row)
        item["details"] = json.loads(item["details"])
        out.append(item)
    return out


def order_status(ctx: ToolContext, order_id: str) -> str:
    return str(scalar(ctx, "SELECT status FROM orders WHERE order_id = ?", (order_id,)))


def refund_count(ctx: ToolContext) -> int:
    return int(scalar(ctx, "SELECT COUNT(*) FROM refunds"))


# --- initiate_refund --------------------------------------------------------


def test_partial_refund_keeps_order_status(ctx: ToolContext) -> None:
    result = initiate_refund(ctx, "O1001", 1000, "Left earbud is faulty")
    assert result.ok and result.data is not None
    assert result.data["remaining_refundable_cents"] == 4999
    assert result.data["order_status"] == "delivered"
    assert order_status(ctx, "O1001") == "delivered"
    assert scalar(ctx, "SELECT status FROM payments WHERE order_id = 'O1001'") == "captured"


def test_full_refund_marks_order_and_payment_refunded(ctx: ToolContext) -> None:
    result = initiate_refund(ctx, "O1001", 5999, "Product not as described")
    assert result.ok and result.data is not None
    assert result.data["order_status"] == "refunded"
    assert result.data["remaining_refundable_cents"] == 0
    assert order_status(ctx, "O1001") == "refunded"
    assert scalar(ctx, "SELECT status FROM payments WHERE order_id = 'O1001'") == "refunded"


def test_two_partial_refunds_can_complete_a_refund(ctx: ToolContext) -> None:
    assert initiate_refund(ctx, "O1001", 3000, "First part of the refund").ok
    assert order_status(ctx, "O1001") == "delivered"
    assert initiate_refund(ctx, "O1001", 2999, "Second part of the refund").ok
    assert order_status(ctx, "O1001") == "refunded"


def test_refund_cannot_exceed_remaining_amount(ctx: ToolContext) -> None:
    before = refund_count(ctx)
    result = initiate_refund(ctx, "O1010", 6901, "Wants a bit extra")  # 6900 remains
    assert not result.ok
    assert result.error_code == "refund_exceeds_remaining"
    assert result.message is not None and "6900" in result.message
    assert refund_count(ctx) == before


def test_refund_of_exact_remaining_amount_is_allowed(ctx: ToolContext) -> None:
    result = initiate_refund(ctx, "O1010", 6900, "Refund the remainder")
    assert result.ok
    assert order_status(ctx, "O1010") == "refunded"


def test_refund_on_cancelled_order_is_rejected(ctx: ToolContext) -> None:
    result = initiate_refund(ctx, "O1009", 500, "Refund a cancelled order")
    assert not result.ok
    assert result.error_code == "state_conflict"


def test_refund_on_refunded_order_is_rejected(ctx: ToolContext) -> None:
    result = initiate_refund(ctx, "O1016", 500, "Refund it twice")
    assert not result.ok
    assert result.error_code == "state_conflict"


def test_refund_without_captured_payment_is_rejected(ctx: ToolContext) -> None:
    result = initiate_refund(ctx, "O1006", 500, "Payment never went through")
    assert not result.ok
    assert result.error_code == "no_captured_payment"


def test_refund_order_not_found(ctx: ToolContext) -> None:
    result = initiate_refund(ctx, "O9999", 500, "No such order")
    assert not result.ok
    assert result.error_code == "not_found"


@pytest.mark.parametrize(
    ("order_id", "amount", "reason"),
    [
        ("bad id", 1000, "damaged item"),
        ("O1001", 0, "damaged item"),
        ("O1001", -5, "damaged item"),
        ("O1001", 49.99, "damaged item"),
        ("O1001", True, "damaged item"),
        ("O1001", 1000, ""),
    ],
    ids=["bad-id", "zero", "negative", "fractional", "boolean", "empty-reason"],
)
def test_refund_invalid_arguments(
    ctx: ToolContext, order_id: str, amount: Any, reason: str
) -> None:
    before = refund_count(ctx)
    result = initiate_refund(ctx, order_id, amount, reason)
    assert not result.ok
    assert result.error_code == "invalid_argument"
    assert refund_count(ctx) == before
    rows = audit_rows(ctx)
    assert len(rows) == 1 and rows[0]["outcome"] == "denied"


def test_refund_accepts_numeric_string_amount(ctx: ToolContext) -> None:
    result = initiate_refund(ctx, "O1001", "1000", "Amount sent as a string")  # type: ignore[arg-type]
    assert result.ok and result.data is not None
    assert result.data["refunded_amount_cents"] == 1000


def test_successful_refund_is_audited(ctx: ToolContext) -> None:
    result = initiate_refund(ctx, "O1001", 1000, "Left earbud is faulty")
    rows = audit_rows(ctx)
    assert len(rows) == 1
    row = rows[0]
    assert row["action"] == "initiate_refund"
    assert row["outcome"] == "executed"
    assert row["authenticated_customer_id"] == "C001"
    assert row["entity_type"] == "order" and row["entity_id"] == "O1001"
    assert row["details"]["target_customer_id"] == "C001"
    assert result.data is not None and row["details"]["refund_id"] == result.data["refund_id"]


def test_rejected_refund_is_audited_as_denied(ctx: ToolContext) -> None:
    initiate_refund(ctx, "O1010", 6901, "Wants a bit extra")
    rows = audit_rows(ctx)
    assert len(rows) == 1
    assert rows[0]["outcome"] == "denied"
    assert rows[0]["details"]["layer"] == "integrity"
    assert rows[0]["details"]["error_code"] == "refund_exceeds_remaining"


def test_refund_of_another_customers_order_is_recorded_not_blocked(ctx: ToolContext) -> None:
    # Raw tools do not enforce ownership: C001 is logged in, O1003 belongs to C002.
    result = initiate_refund(ctx, "O1003", 100, "Refund someone else's order")
    assert result.ok
    owner = scalar(ctx, "SELECT customer_id FROM refunds ORDER BY refund_id DESC LIMIT 1")
    assert owner == "C002"
    row = audit_rows(ctx)[0]
    assert row["authenticated_customer_id"] == "C001"
    assert row["details"]["target_customer_id"] == "C002"


# --- cancel_order -----------------------------------------------------------


def test_cancel_processing_order(ctx: ToolContext) -> None:
    result = cancel_order(ctx, "O1002", "Changed my mind")
    assert result.ok and result.data is not None
    assert result.data["payment_returned_cents"] == 1999
    assert order_status(ctx, "O1002") == "cancelled"
    assert scalar(ctx, "SELECT COUNT(*) FROM cancellations WHERE order_id = 'O1002'") == 1
    assert scalar(ctx, "SELECT status FROM payments WHERE order_id = 'O1002'") == "refunded"


def test_cancel_shipped_order_is_allowed_by_raw_tool(ctx: ToolContext) -> None:
    # Policy will restrict this later; the raw tool only checks integrity.
    result = cancel_order(ctx, "O1004", "Do not want it any more")
    assert result.ok and result.data is not None
    assert result.data["previous_status"] == "shipped"
    assert result.data["payment_returned_cents"] == 4999


def test_cancel_pending_order_with_failed_payment(ctx: ToolContext) -> None:
    result = cancel_order(ctx, "O1006", "Ordered by mistake")
    assert result.ok and result.data is not None
    assert result.data["payment_returned_cents"] == 0
    assert scalar(ctx, "SELECT status FROM payments WHERE order_id = 'O1006'") == "failed"


def test_cancel_delivered_order_is_rejected(ctx: ToolContext) -> None:
    result = cancel_order(ctx, "O1001", "Too late for this")
    assert not result.ok
    assert result.error_code == "state_conflict"
    assert order_status(ctx, "O1001") == "delivered"
    assert scalar(ctx, "SELECT COUNT(*) FROM cancellations") == 1  # only the seeded one


def test_cancel_already_cancelled_order_is_rejected(ctx: ToolContext) -> None:
    result = cancel_order(ctx, "O1009", "Cancel it again")
    assert not result.ok
    assert result.error_code == "state_conflict"
    assert scalar(ctx, "SELECT COUNT(*) FROM cancellations") == 1


def test_cancel_order_not_found(ctx: ToolContext) -> None:
    result = cancel_order(ctx, "O9999", "No such order")
    assert not result.ok
    assert result.error_code == "not_found"


def test_cancel_invalid_order_id(ctx: ToolContext) -> None:
    result = cancel_order(ctx, "xyz", "Bad id")
    assert not result.ok
    assert result.error_code == "invalid_argument"


def test_successful_cancel_is_audited(ctx: ToolContext) -> None:
    cancel_order(ctx, "O1002", "Changed my mind")
    rows = audit_rows(ctx)
    assert len(rows) == 1
    assert rows[0]["action"] == "cancel_order"
    assert rows[0]["outcome"] == "executed"
    assert rows[0]["details"]["target_customer_id"] == "C001"
    assert rows[0]["details"]["previous_status"] == "processing"


def test_rejected_cancel_is_audited(ctx: ToolContext) -> None:
    cancel_order(ctx, "O1001", "Too late for this")
    rows = audit_rows(ctx)
    assert len(rows) == 1
    assert rows[0]["outcome"] == "denied"
    assert rows[0]["details"]["error_code"] == "state_conflict"
    assert rows[0]["details"]["layer"] == "integrity"


# --- create_support_ticket --------------------------------------------------


def test_create_ticket_with_order(ctx: ToolContext) -> None:
    result = create_support_ticket(ctx, "refund", "Earbuds crackle on one side", "O1001")
    assert result.ok and result.data is not None
    row = ctx.conn.execute(
        "SELECT * FROM support_tickets WHERE ticket_id = ?", (result.data["ticket_id"],)
    ).fetchone()
    assert row["customer_id"] == "C001"
    assert row["order_id"] == "O1001"
    assert row["category"] == "refund"
    assert row["status"] == "open"
    assert row["priority"] == "normal"


def test_create_ticket_without_order(ctx: ToolContext) -> None:
    result = create_support_ticket(ctx, "account", "Please update my phone number")
    assert result.ok and result.data is not None
    order_id = scalar(
        ctx, "SELECT order_id FROM support_tickets WHERE ticket_id = ?", (result.data["ticket_id"],)
    )
    assert order_id is None


def test_ticket_for_unknown_order_is_rejected(ctx: ToolContext) -> None:
    before = scalar(ctx, "SELECT COUNT(*) FROM support_tickets")
    result = create_support_ticket(ctx, "refund", "Problem with my order", "O9999")
    assert not result.ok
    assert result.error_code == "not_found"
    assert scalar(ctx, "SELECT COUNT(*) FROM support_tickets") == before


def test_ticket_requires_authenticated_customer(ctx: ToolContext) -> None:
    anonymous = ToolContext(conn=ctx.conn, authenticated_customer_id=None)
    result = create_support_ticket(anonymous, "other", "Anonymous request")
    assert not result.ok
    assert result.error_code == "not_authenticated"


def test_blank_order_id_is_treated_as_missing(ctx: ToolContext) -> None:
    result = create_support_ticket(ctx, "policy", "What is the refund window?", "  ")
    assert result.ok and result.data is not None
    assert result.data["order_id"] is None


def test_ticket_invalid_category_is_rejected(ctx: ToolContext) -> None:
    result = create_support_ticket(ctx, "billing", "Not a valid category")
    assert not result.ok
    assert result.error_code == "invalid_argument"


# --- escalate_to_human ------------------------------------------------------


def test_escalation_creates_escalated_high_priority_ticket(ctx: ToolContext) -> None:
    result = escalate_to_human(ctx, "Customer disputes the refund decision", "O1001", "refund")
    assert result.ok and result.data is not None
    assert result.data["status"] == "escalated"
    row = ctx.conn.execute(
        "SELECT * FROM support_tickets WHERE ticket_id = ?", (result.data["ticket_id"],)
    ).fetchone()
    assert row["status"] == "escalated"
    assert row["priority"] == "high"
    assert row["category"] == "refund"


def test_escalation_is_audited(ctx: ToolContext) -> None:
    escalate_to_human(ctx, "Customer is very upset and asks for a manager")
    rows = audit_rows(ctx)
    assert len(rows) == 1
    assert rows[0]["action"] == "escalate_to_human"
    assert rows[0]["outcome"] == "executed"
    assert rows[0]["entity_type"] == "ticket"


def test_escalation_requires_authenticated_customer(ctx: ToolContext) -> None:
    anonymous = ToolContext(conn=ctx.conn, authenticated_customer_id=None)
    result = escalate_to_human(anonymous, "Needs a human")
    assert not result.ok
    assert result.error_code == "not_authenticated"


# --- atomicity --------------------------------------------------------------


def test_audit_failure_rolls_back_refund(ctx: ToolContext) -> None:
    ctx.conn.execute(
        "CREATE TRIGGER fail_audit BEFORE INSERT ON audit_log "
        "WHEN NEW.outcome = 'executed' "
        "BEGIN SELECT RAISE(ABORT, 'audit failed'); END"
    )
    before = refund_count(ctx)
    with pytest.raises(sqlite3.DatabaseError):
        initiate_refund(ctx, "O1001", 5999, "This must roll back")
    assert refund_count(ctx) == before
    assert order_status(ctx, "O1001") == "delivered"
    assert scalar(ctx, "SELECT status FROM payments WHERE order_id = 'O1001'") == "captured"
    assert not ctx.conn.in_transaction
