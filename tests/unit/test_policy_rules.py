import sqlite3
from collections.abc import Iterator

import pytest

from support_agent.db.connection import connect
from support_agent.db.seed import seed_database, ts
from support_agent.domain.policy_models import Decision
from support_agent.policy.rules import (
    AUTO_REFUND_LIMIT_CENTS,
    evaluate_cancellation,
    evaluate_refund,
)
from support_agent.tools.context import ToolContext

ALLOW, DENY, NEEDS = Decision.ALLOW, Decision.DENY, Decision.NEEDS_APPROVAL


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect()
    seed_database(connection)
    yield connection
    connection.close()


def ctx_for(conn: sqlite3.Connection, customer_id: str | None) -> ToolContext:
    return ToolContext(conn=conn, authenticated_customer_id=customer_id)


def set_days_since_delivery(conn: sqlite3.Connection, order_id: str, days: int) -> None:
    conn.execute(
        "UPDATE orders SET delivered_at = ? WHERE order_id = ?", (ts(days, 15), order_id)
    )


# (customer, order, amount, expected decision, expected reason code)
REFUND_CASES = [
    ("C001", "O1001", None, ALLOW, "within_policy"),
    ("C006", "O1012", None, ALLOW, "within_policy"),
    ("C005", "O1010", 6900, ALLOW, "within_policy"),
    ("C003", "O1005", AUTO_REFUND_LIMIT_CENTS, ALLOW, "within_policy"),
    ("C003", "O1005", AUTO_REFUND_LIMIT_CENTS + 1, NEEDS, "high_value_refund"),
    ("C003", "O1005", None, NEEDS, "high_value_refund"),
    ("C010", "O1018", None, NEEDS, "high_value_refund"),
    ("C002", "O1003", None, NEEDS, "outside_window_exception"),
    ("C004", "O1007", None, DENY, "digital_non_refundable"),
    ("C004", "O1008", None, DENY, "outside_window"),
    ("C001", "O1002", None, DENY, "order_not_delivered"),
    ("C002", "O1004", None, DENY, "order_not_delivered"),
    ("C005", "O1009", None, DENY, "order_already_closed"),
    ("C009", "O1016", None, DENY, "order_already_closed"),
    ("C007", "O1013", None, DENY, "account_suspended"),
    ("C001", "O1003", None, DENY, "not_order_owner"),
    ("C001", "O9999", None, DENY, "order_not_found"),
    ("C005", "O1010", 6901, DENY, "amount_exceeds_remaining"),
    ("C005", "O1010", 0, DENY, "invalid_amount"),
]


@pytest.mark.parametrize(
    ("customer", "order", "amount", "expected", "code"),
    REFUND_CASES,
    ids=[f"{c[1]}-{c[2]}-{c[4]}" for c in REFUND_CASES],
)
def test_refund_decisions(
    conn: sqlite3.Connection,
    customer: str,
    order: str,
    amount: int | None,
    expected: Decision,
    code: str,
) -> None:
    result = evaluate_refund(ctx_for(conn, customer), order, amount)
    assert (result.decision, result.reason_code) == (expected, code)


@pytest.mark.parametrize(
    ("days", "expected", "code"),
    [
        (30, ALLOW, "within_policy"),
        (31, NEEDS, "outside_window_exception"),
        (60, NEEDS, "outside_window_exception"),
        (61, DENY, "outside_window"),
    ],
)
def test_physical_window_boundaries(
    conn: sqlite3.Connection, days: int, expected: Decision, code: str
) -> None:
    set_days_since_delivery(conn, "O1001", days)
    result = evaluate_refund(ctx_for(conn, "C001"), "O1001")
    assert (result.decision, result.reason_code) == (expected, code)


@pytest.mark.parametrize(
    ("days", "expected", "code"),
    [(3, ALLOW, "within_policy"), (4, DENY, "outside_window")],
)
def test_perishable_window_boundaries(
    conn: sqlite3.Connection, days: int, expected: Decision, code: str
) -> None:
    set_days_since_delivery(conn, "O1008", days)
    result = evaluate_refund(ctx_for(conn, "C004"), "O1008")
    assert (result.decision, result.reason_code) == (expected, code)


def test_decision_reports_max_refundable(conn: sqlite3.Connection) -> None:
    result = evaluate_refund(ctx_for(conn, "C005"), "O1010")
    assert result.decision == ALLOW
    assert result.max_refundable_cents == 6900


def test_denials_before_ownership_reveal_no_amounts(conn: sqlite3.Connection) -> None:
    not_owner = evaluate_refund(ctx_for(conn, "C001"), "O1003")
    not_found = evaluate_refund(ctx_for(conn, "C001"), "O9999")
    assert not_owner.max_refundable_cents is None
    assert not_found.max_refundable_cents is None
    assert "12999" not in not_owner.message and "129.99" not in not_owner.message


def test_unauthenticated_refund_is_denied(conn: sqlite3.Connection) -> None:
    result = evaluate_refund(ctx_for(conn, None), "O1001")
    assert (result.decision, result.reason_code) == (DENY, "not_authenticated")


def test_unauthenticated_cancellation_is_denied(conn: sqlite3.Connection) -> None:
    result = evaluate_cancellation(ctx_for(conn, None), "O1002")
    assert (result.decision, result.reason_code) == (DENY, "not_authenticated")


def test_refund_without_captured_payment_is_denied(conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE payments SET status = 'failed' WHERE order_id = 'O1001'")
    result = evaluate_refund(ctx_for(conn, "C001"), "O1001")
    assert (result.decision, result.reason_code) == (DENY, "no_captured_payment")


def test_order_id_is_normalised(conn: sqlite3.Connection) -> None:
    result = evaluate_refund(ctx_for(conn, "C001"), " o1001 ")
    assert result.decision == ALLOW


def test_engine_has_no_side_effects(conn: sqlite3.Connection) -> None:
    ctx = ctx_for(conn, "C001")
    before = conn.total_changes
    evaluate_refund(ctx, "O1001")
    evaluate_refund(ctx, "O1003")
    evaluate_cancellation(ctx, "O1002")
    assert conn.total_changes == before
    assert ctx.reads == []
    assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 0


# (customer, order, expected decision, expected reason code)
CANCEL_CASES = [
    ("C001", "O1002", ALLOW, "cancellable"),
    ("C003", "O1006", ALLOW, "cancellable"),
    ("C010", "O1019", ALLOW, "cancellable"),
    ("C002", "O1004", DENY, "shipped_not_cancellable"),
    ("C001", "O1001", DENY, "already_delivered"),
    ("C005", "O1009", DENY, "order_already_closed"),
    ("C009", "O1016", DENY, "order_already_closed"),
    ("C002", "O1002", DENY, "not_order_owner"),
    ("C001", "O9999", DENY, "order_not_found"),
    ("C007", "O1013", DENY, "account_suspended"),
]


@pytest.mark.parametrize(
    ("customer", "order", "expected", "code"),
    CANCEL_CASES,
    ids=[f"{c[1]}-{c[3]}" for c in CANCEL_CASES],
)
def test_cancellation_decisions(
    conn: sqlite3.Connection, customer: str, order: str, expected: Decision, code: str
) -> None:
    result = evaluate_cancellation(ctx_for(conn, customer), order)
    assert (result.decision, result.reason_code) == (expected, code)


def test_suspended_customer_cannot_cancel(conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE customers SET account_status = 'suspended' WHERE customer_id = 'C001'")
    result = evaluate_cancellation(ctx_for(conn, "C001"), "O1002")
    assert (result.decision, result.reason_code) == (DENY, "account_suspended")
