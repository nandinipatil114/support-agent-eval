"""Tests that need a running Ollama server. Run with: python -m pytest -m live"""

import pytest

from support_agent.agents.tool_specs import specs_for
from support_agent.llm.client import check_ollama, make_agent_model

pytestmark = pytest.mark.live


def test_model_calls_the_order_lookup_tool() -> None:
    ok, detail = check_ollama()
    if not ok:
        pytest.skip(detail)
    messages = [
        {"role": "system", "content": "You are a support agent. Use tools to look up facts."},
        {"role": "user", "content": "Where is my phone case order, O1002?"},
    ]
    response = make_agent_model().chat(messages, specs_for(["get_order_details"]))
    assert [call.name for call in response.tool_calls] == ["get_order_details"]
    assert str(response.tool_calls[0].arguments.get("order_id", "")).upper() == "O1002"
