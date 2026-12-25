from types import SimpleNamespace as NS
from typing import Any

import httpx
import ollama
import pytest

from support_agent.llm.client import LLMError, OllamaChatModel, make_agent_model
from support_agent.llm.fakes import ScriptedChatModel, text_response, tool_response


def fake_response(
    content: str = "", tool_calls: list[Any] | None = None, prompt: int = 12, completion: int = 7
) -> NS:
    return NS(
        message=NS(content=content, tool_calls=tool_calls),
        prompt_eval_count=prompt,
        eval_count=completion,
    )


class StubClient:
    def __init__(self, response: NS | None = None, error: Exception | None = None) -> None:
        self.response = response
        self.error = error
        self.kwargs: dict[str, Any] = {}

    def chat(self, **kwargs: Any) -> NS:
        self.kwargs = kwargs
        if self.error is not None:
            raise self.error
        assert self.response is not None
        return self.response


def model_with(stub: StubClient, **kwargs: Any) -> OllamaChatModel:
    return OllamaChatModel("test-model", client=stub, **kwargs)


def test_text_reply_is_parsed() -> None:
    stub = StubClient(fake_response("Hello there"))
    reply = model_with(stub).chat([{"role": "user", "content": "hi"}])
    assert reply.content == "Hello there"
    assert reply.tool_calls == ()
    assert (reply.prompt_tokens, reply.completion_tokens) == (12, 7)


def test_tool_calls_are_parsed() -> None:
    call = NS(function=NS(name="get_order_details", arguments={"order_id": "O1002"}))
    reply = model_with(StubClient(fake_response(tool_calls=[call]))).chat([])
    assert len(reply.tool_calls) == 1
    assert reply.tool_calls[0].name == "get_order_details"
    assert reply.tool_calls[0].arguments == {"order_id": "O1002"}


def test_missing_token_counts_become_zero() -> None:
    response = NS(
        message=NS(content=None, tool_calls=None), prompt_eval_count=None, eval_count=None
    )
    reply = model_with(StubClient(response)).chat([])
    assert (reply.content, reply.prompt_tokens, reply.completion_tokens) == ("", 0, 0)


def test_options_are_sent_and_seed_is_optional() -> None:
    stub = StubClient(fake_response("ok"))
    model_with(stub, temperature=0.3, num_ctx=4096).chat([])
    assert stub.kwargs["options"] == {"temperature": 0.3, "num_ctx": 4096}
    assert stub.kwargs["model"] == "test-model"

    seeded = StubClient(fake_response("ok"))
    model_with(seeded, seed=7).chat([])
    assert seeded.kwargs["options"]["seed"] == 7


def test_empty_tool_list_is_sent_as_none() -> None:
    stub = StubClient(fake_response("ok"))
    model_with(stub).chat([], tools=[])
    assert stub.kwargs["tools"] is None


@pytest.mark.parametrize(
    "error",
    [
        ConnectionError("refused"),
        TimeoutError("slow"),
        httpx.ConnectError("down"),
        ollama.ResponseError("model not found"),
    ],
)
def test_server_errors_become_llm_error(error: Exception) -> None:
    with pytest.raises(LLMError, match="test-model"):
        model_with(StubClient(error=error)).chat([])


def test_factory_builds_without_contacting_the_server() -> None:
    assert make_agent_model().model


def test_scripted_model_replays_in_order_and_records_calls() -> None:
    model = ScriptedChatModel(
        [tool_response("get_order_details", {"order_id": "O1"}), text_response("done")]
    )
    messages: list[dict[str, Any]] = [{"role": "user", "content": "hi"}]
    first = model.chat(messages)
    messages.append({"role": "assistant", "content": "later change"})
    second = model.chat(messages)
    assert first.tool_calls[0].name == "get_order_details"
    assert second.content == "done"
    assert len(model.calls[0][0]) == 1
    assert len(model.calls[1][0]) == 2


def test_scripted_model_runs_out() -> None:
    model = ScriptedChatModel([text_response("only one")])
    model.chat([])
    with pytest.raises(LLMError, match="no responses left"):
        model.chat([])
