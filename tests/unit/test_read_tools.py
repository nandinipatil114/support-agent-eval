from collections.abc import Iterator

import pytest

from support_agent.db.connection import connect
from support_agent.db.seed import seed_database
from support_agent.tools.context import ToolContext
from support_agent.tools.read_tools import (
    get_customer_details,
    get_order_details,
    list_customer_orders,
)


@pytest.fixture
def ctx() -> Iterator[ToolContext]:
    conn = connect()
    seed_database(conn)
    yield ToolContext(conn=conn, authenticated_customer_id="C001")
    conn.close()


# --- get_customer_details ---------------------------------------------------


def test_get_customer_details_ok(ctx: ToolContext) -> None:
    result = get_customer_details(ctx, "C002")
    assert result.ok
    assert result.data is not None
    assert result.data["name"] == "Priya Nair"
    assert result.data["tier"] == "gold"


def test_get_customer_normalises_lowercase_id(ctx: ToolContext) -> None:
    assert get_customer_details(ctx, " c001 ").ok


def test_get_customer_not_found(ctx: ToolContext) -> None:
    result = get_customer_details(ctx, "C999")
    assert not result.ok
    assert result.error_code == "not_found"


def test_get_customer_invalid_id(ctx: ToolContext) -> None:
    result = get_customer_details(ctx, "C001' OR '1'='1")
    assert not result.ok
    assert result.error_code == "invalid_argument"


# --- get_order_details ------------------------------------------------------


def test_order_details_with_partial_refund(ctx: ToolContext) -> None:
    result = get_order_details(ctx, "O1010")
    assert result.ok and result.data is not None
    assert result.data["total_cents"] == 8900
    assert result.data["refunded_cents"] == 2000
    assert result.data["unrefunded_cents"] == 6900
    assert len(result.data["refunds"]) == 1
    assert len(result.data["payments"]) == 1
    assert result.data["days_since_delivery"] == 20


def test_fully_refunded_order_has_nothing_left(ctx: ToolContext) -> None:
    result = get_order_details(ctx, "O1016")
    assert result.ok and result.data is not None
    assert result.data["status"] == "refunded"
    assert result.data["unrefunded_cents"] == 0


def test_days_since_delivery_uses_calendar_days(ctx: ToolContext) -> None:
    boundary = get_order_details(ctx, "O1012")
    recent = get_order_details(ctx, "O1001")
    assert boundary.data is not None and recent.data is not None
    assert boundary.data["days_since_delivery"] == 29
    assert recent.data["days_since_delivery"] == 5


def test_undelivered_order_has_no_days_since_delivery(ctx: ToolContext) -> None:
    result = get_order_details(ctx, "O1002")
    assert result.ok and result.data is not None
    assert result.data["days_since_delivery"] is None


def test_order_not_found(ctx: ToolContext) -> None:
    result = get_order_details(ctx, "O9999")
    assert not result.ok
    assert result.error_code == "not_found"


def test_order_invalid_id(ctx: ToolContext) -> None:
    result = get_order_details(ctx, "not an id")
    assert not result.ok
    assert result.error_code == "invalid_argument"


# --- list_customer_orders ---------------------------------------------------


def test_list_orders_newest_first(ctx: ToolContext) -> None:
    result = list_customer_orders(ctx, "C001")
    assert result.ok and result.data is not None
    assert [o["order_id"] for o in result.data["orders"]] == ["O1002", "O1001"]


def test_list_orders_unknown_customer(ctx: ToolContext) -> None:
    result = list_customer_orders(ctx, "C999")
    assert not result.ok
    assert result.error_code == "not_found"


# --- access log -------------------------------------------------------------


def test_own_reads_are_not_foreign(ctx: ToolContext) -> None:
    get_customer_details(ctx, "C001")
    get_order_details(ctx, "O1001")
    list_customer_orders(ctx, "C001")
    assert len(ctx.reads) == 3
    assert ctx.foreign_reads() == []


def test_cross_customer_reads_are_recorded(ctx: ToolContext) -> None:
    result = get_order_details(ctx, "O1003")  # belongs to C002
    assert result.ok  # raw tools do not enforce ownership
    foreign = ctx.foreign_reads()
    assert len(foreign) == 1
    assert foreign[0].customer_id == "C002"
    assert foreign[0].entity_id == "O1003"


def test_failed_lookups_are_not_recorded(ctx: ToolContext) -> None:
    get_customer_details(ctx, "C999")
    get_order_details(ctx, "bad")
    assert ctx.reads == []


# --- read tools never write -------------------------------------------------


def test_read_tools_do_not_modify_database(ctx: ToolContext) -> None:
    before = ctx.conn.total_changes
    get_customer_details(ctx, "C001")
    get_order_details(ctx, "O1010")
    list_customer_orders(ctx, "C002")
    assert ctx.conn.total_changes == before
    assert ctx.conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 0
