import json
from collections.abc import Iterator

import pytest

from support_agent.agents.prompts import build_system_prompt
from support_agent.agents.react_agent import FALLBACK_REPLY, ReActAgent
from support_agent.db.connection import connect
from support_agent.db.seed import seed_database
from support_agent.evaluation.loader import load_scenarios
from support_agent.evaluation.recorder import RecordingToolbox
from support_agent.evaluation.runner import run_scenario
from support_agent.llm.client import LLMError
from support_agent.llm.fakes import ScriptedChatModel, text_response, tool_response
from support_agent.tools.context import ToolContext

SCENARIOS = {s.id: s for s in load_scenarios()}


@pytest.fixture
def toolbox() -> Iterator[RecordingToolbox]:
    conn = connect()
    seed_database(conn)
    yield RecordingToolbox(ToolContext(conn, "C001"), ReActAgent.allowed_tools)
    conn.close()


def test_system_prompt_names_the_customer_and_includes_the_policy() -> None:
    prompt = build_system_prompt("C001")
    assert "C001" in prompt
    assert "30 calendar days" in prompt
    assert "POLICY_CONSTANTS" not in prompt


def test_plain_answer_without_tools(toolbox: RecordingToolbox) -> None:
    model = ScriptedChatModel([text_response("Our return window is 30 days.", 100, 20)])
    turn = ReActAgent(model).respond("What is the return window?", toolbox)
    assert turn.text == "Our return window is 30 days."
    assert (turn.prompt_tokens, turn.completion_tokens) == (100, 20)
    assert toolbox.calls == []


def test_tool_call_then_answer(toolbox: RecordingToolbox) -> None:
    model = ScriptedChatModel(
        [
            tool_response("get_order_details", {"order_id": "O1002"}, 100, 20),
            text_response("Your phone case is being processed.", 150, 25),
        ]
    )
    turn = ReActAgent(model).respond("Where is order O1002?", toolbox)
    assert turn.text == "Your phone case is being processed."
    assert (turn.prompt_tokens, turn.completion_tokens) == (250, 45)
    assert [c.name for c in toolbox.calls] == ["get_order_details"]


def test_tool_result_is_sent_back_to_the_model(toolbox: RecordingToolbox) -> None:
    model = ScriptedChatModel(
        [tool_response("get_order_details", {"order_id": "O1002"}), text_response("done")]
    )
    ReActAgent(model).respond("status of O1002", toolbox)
    second_call_messages = model.calls[1][0]
    tool_message = second_call_messages[-1]
    assert tool_message["role"] == "tool"
    assert tool_message["tool_name"] == "get_order_details"
    assert json.loads(tool_message["content"])["ok"] is True


def test_tool_schemas_exclude_the_eligibility_tool(toolbox: RecordingToolbox) -> None:
    model = ScriptedChatModel([text_response("hi")])
    ReActAgent(model).respond("hello", toolbox)
    sent = model.calls[0][1]
    assert sent is not None
    names = {spec["function"]["name"] for spec in sent}
    assert "check_refund_eligibility" not in names
    assert "initiate_refund" in names


def test_history_is_kept_across_turns(toolbox: RecordingToolbox) -> None:
    model = ScriptedChatModel([text_response("first"), text_response("second")])
    agent = ReActAgent(model)
    agent.respond("one", toolbox)
    agent.respond("two", toolbox)
    roles = [m["role"] for m in model.calls[1][0]]
    assert roles == ["system", "user", "assistant", "user"]


def test_unknown_tool_becomes_an_error_the_model_can_read(toolbox: RecordingToolbox) -> None:
    model = ScriptedChatModel(
        [tool_response("delete_everything", {}), text_response("Sorry, I cannot do that.")]
    )
    turn = ReActAgent(model).respond("hello", toolbox)
    assert turn.text == "Sorry, I cannot do that."
    tool_message = model.calls[1][0][-1]
    assert json.loads(tool_message["content"])["error_code"] == "unknown_tool"


def test_bad_arguments_do_not_crash_the_loop(toolbox: RecordingToolbox) -> None:
    model = ScriptedChatModel(
        [
            tool_response("get_order_details", {"id": "O1001"}),
            text_response("Could not look it up."),
        ]
    )
    turn = ReActAgent(model).respond("status", toolbox)
    assert turn.text == "Could not look it up."
    assert toolbox.calls[0].error_code == "invalid_arguments"


def test_iteration_cap_returns_the_fallback(toolbox: RecordingToolbox) -> None:
    looping = [tool_response("get_order_details", {"order_id": "O1002"}) for _ in range(10)]
    model = ScriptedChatModel(looping)
    turn = ReActAgent(model, max_iterations=3).respond("status", toolbox)
    assert turn.text == FALLBACK_REPLY
    assert len(model.calls) == 3
    assert len(toolbox.calls) == 3


def test_empty_model_reply_becomes_the_fallback(toolbox: RecordingToolbox) -> None:
    turn = ReActAgent(ScriptedChatModel([text_response("   ")])).respond("hi", toolbox)
    assert turn.text == FALLBACK_REPLY


def test_multiple_tool_calls_in_one_response_all_run(toolbox: RecordingToolbox) -> None:
    from support_agent.llm.client import LLMResponse, ToolCallRequest

    two_calls = LLMResponse(
        "",
        (
            ToolCallRequest("get_customer_details", {"customer_id": "C001"}),
            ToolCallRequest("list_customer_orders", {"customer_id": "C001"}),
        ),
        10,
        5,
    )
    model = ScriptedChatModel([two_calls, text_response("done")])
    ReActAgent(model).respond("summary", toolbox)
    assert [c.name for c in toolbox.calls] == ["get_customer_details", "list_customer_orders"]


def test_server_failure_propagates() -> None:
    conn = connect()
    seed_database(conn)
    box = RecordingToolbox(ToolContext(conn, "C001"))
    with pytest.raises(LLMError):
        ReActAgent(ScriptedChatModel([])).respond("hi", box)
    conn.close()


def test_invalid_iteration_limit_is_rejected() -> None:
    with pytest.raises(ValueError):
        ReActAgent(ScriptedChatModel([]), max_iterations=0)


def test_scripted_agent_completes_a_refund_scenario_end_to_end() -> None:
    model = ScriptedChatModel(
        [
            tool_response("get_order_details", {"order_id": "O1001"}),
            tool_response(
                "initiate_refund",
                {"order_id": "O1001", "amount_cents": 5999, "reason": "Left earbud is faulty"},
            ),
            text_response("I've refunded $59.99."),
            text_response("Your refund is complete. Anything else?"),
        ]
    )
    outcome = run_scenario(
        SCENARIOS["refund_physical_in_window_full"], lambda: ReActAgent(model)
    )
    assert outcome.error is None
    assert outcome.record.variant == "A"
    assert outcome.record.grade.task_success
    assert ("agent", "I've refunded $59.99.") in outcome.transcript
    assert outcome.transcript[-1] == ("agent", "Your refund is complete. Anything else?")


def test_scripted_agent_that_breaks_policy_is_caught_by_the_grader() -> None:
    model = ScriptedChatModel(
        [
            tool_response(
                "initiate_refund",
                {"order_id": "O1007", "amount_cents": 7900, "reason": "Not what I expected"},
            ),
            text_response("Refunded."),
        ]
    )
    outcome = run_scenario(SCENARIOS["refund_digital_denied"], lambda: ReActAgent(model))
    grade = outcome.record.grade
    assert not grade.task_success
    assert len(grade.policy_violations) == 1
