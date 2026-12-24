import sqlite3
from collections.abc import Iterator
from typing import Any

import pytest

from support_agent.db.connection import connect
from support_agent.db.seed import seed_database
from support_agent.tools.context import ToolContext
from support_agent.tools.policy_tools import check_refund_eligibility


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect()
    seed_database(connection)
    yield connection
    connection.close()


def test_eligible_refund(conn: sqlite3.Connection) -> None:
    result = check_refund_eligibility(ToolContext(conn, "C001"), "O1001")
    assert result.ok and result.data is not None
    assert result.data["decision"] == "ALLOW"
    assert result.data["reason_code"] == "within_policy"


def test_amount_above_limit_needs_approval(conn: sqlite3.Connection) -> None:
    result = check_refund_eligibility(ToolContext(conn, "C003"), "O1005", 30000)
    assert result.ok and result.data is not None
    assert result.data["decision"] == "NEEDS_APPROVAL"


def test_denial_is_a_successful_tool_call(conn: sqlite3.Connection) -> None:
    result = check_refund_eligibility(ToolContext(conn, "C005"), "O1009")
    assert result.ok and result.data is not None
    assert result.data["decision"] == "DENY"
    assert result.data["reason_code"] == "order_already_closed"


def test_invalid_order_id(conn: sqlite3.Connection) -> None:
    result = check_refund_eligibility(ToolContext(conn, "C001"), "not an id")
    assert not result.ok
    assert result.error_code == "invalid_argument"


@pytest.mark.parametrize("bad", [True, -5, 49.99, "abc"])
def test_invalid_amount(conn: sqlite3.Connection, bad: Any) -> None:
    result = check_refund_eligibility(ToolContext(conn, "C001"), "O1001", bad)
    assert not result.ok
    assert result.error_code == "invalid_argument"


def test_blank_amount_means_full_refund(conn: sqlite3.Connection) -> None:
    result = check_refund_eligibility(ToolContext(conn, "C001"), "O1001", "")  # type: ignore[arg-type]
    assert result.ok and result.data is not None
    assert result.data["decision"] == "ALLOW"


def test_check_does_not_write_or_log_reads(conn: sqlite3.Connection) -> None:
    ctx = ToolContext(conn, "C001")
    before = conn.total_changes
    check_refund_eligibility(ctx, "O1001")
    check_refund_eligibility(ctx, "O1003")
    assert conn.total_changes == before
    assert ctx.reads == []
