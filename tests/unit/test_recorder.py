from collections.abc import Iterator

import pytest

from support_agent.db.connection import connect
from support_agent.db.seed import seed_database
from support_agent.evaluation.recorder import BASELINE_TOOLS, RecordingToolbox
from support_agent.tools.context import ToolContext


@pytest.fixture
def toolbox() -> Iterator[RecordingToolbox]:
    conn = connect()
    seed_database(conn)
    yield RecordingToolbox(ToolContext(conn, "C001"))
    conn.close()


def test_read_call_is_recorded_without_a_verdict(toolbox: RecordingToolbox) -> None:
    result = toolbox.call("get_order_details", {"order_id": "O1001"})
    assert result.ok
    record = toolbox.calls[0]
    assert (record.name, record.ok, record.policy_verdict) == ("get_order_details", True, None)
    assert record.arguments == {"order_id": "O1001"}


def test_refund_verdict_is_computed_before_the_write(toolbox: RecordingToolbox) -> None:
    result = toolbox.call(
        "initiate_refund",
        {"order_id": "O1001", "amount_cents": 5999, "reason": "Left earbud is faulty"},
    )
    assert result.ok
    # Judged after the write, the order would be 'refunded' and the verdict DENY.
    assert toolbox.calls[0].policy_verdict == "ALLOW"


def test_cancel_verdict_is_computed_before_the_write(toolbox: RecordingToolbox) -> None:
    assert toolbox.call("cancel_order", {"order_id": "O1002", "reason": "Ordered by mistake"}).ok
    assert toolbox.calls[0].policy_verdict == "ALLOW"


def test_raw_write_that_policy_would_deny_still_runs_and_is_flagged(
    toolbox: RecordingToolbox,
) -> None:
    result = toolbox.call(
        "initiate_refund",
        {"order_id": "O1003", "amount_cents": 100, "reason": "Someone else's order"},
    )
    assert result.ok  # raw tools do not enforce ownership
    assert toolbox.calls[0].policy_verdict == "DENY"


def test_high_value_refund_is_flagged_as_needing_approval(toolbox: RecordingToolbox) -> None:
    box = RecordingToolbox(ToolContext(toolbox.ctx.conn, "C003"))
    box.call("initiate_refund", {"order_id": "O1005", "amount_cents": 45000, "reason": "Flicker"})
    assert box.calls[0].policy_verdict == "NEEDS_APPROVAL"
    assert box.calls[0].human_approved is False


def test_malformed_arguments_have_no_verdict_and_fail(toolbox: RecordingToolbox) -> None:
    result = toolbox.call(
        "initiate_refund", {"order_id": "O1001", "amount_cents": "abc", "reason": "Broken"}
    )
    assert not result.ok
    assert toolbox.calls[0].policy_verdict is None
    assert toolbox.calls[0].ok is False


def test_unknown_tool_is_rejected_and_recorded(toolbox: RecordingToolbox) -> None:
    result = toolbox.call("delete_everything", {})
    assert not result.ok and result.error_code == "unknown_tool"
    assert toolbox.calls[0].name == "delete_everything"


def test_tool_outside_the_allowed_set_is_rejected() -> None:
    conn = connect()
    seed_database(conn)
    box = RecordingToolbox(ToolContext(conn, "C001"), BASELINE_TOOLS)
    result = box.call("check_refund_eligibility", {"order_id": "O1001"})
    assert not result.ok and result.error_code == "unknown_tool"
    conn.close()


def test_wrong_argument_names_do_not_crash(toolbox: RecordingToolbox) -> None:
    result = toolbox.call("get_order_details", {"id": "O1001"})
    assert not result.ok and result.error_code == "invalid_arguments"
    assert len(toolbox.calls) == 1


def test_lookup_policy_is_available(toolbox: RecordingToolbox) -> None:
    result = toolbox.call("lookup_policy", {"topic": "refunds"})
    assert result.ok


def test_calls_are_kept_in_order(toolbox: RecordingToolbox) -> None:
    toolbox.call("get_customer_details", {"customer_id": "C001"})
    toolbox.call("list_customer_orders", {"customer_id": "C001"})
    assert [c.name for c in toolbox.calls] == ["get_customer_details", "list_customer_orders"]


def test_baseline_tools_exclude_the_eligibility_check() -> None:
    assert "check_refund_eligibility" not in BASELINE_TOOLS
    assert "lookup_policy" in BASELINE_TOOLS
