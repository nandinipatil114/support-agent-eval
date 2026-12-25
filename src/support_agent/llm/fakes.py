"""A scripted ChatModel for tests: returns prepared responses in order."""

import copy
from collections.abc import Sequence
from typing import Any

from support_agent.llm.client import LLMError, LLMResponse, ToolCallRequest


def text_response(text: str, prompt_tokens: int = 10, completion_tokens: int = 5) -> LLMResponse:
    return LLMResponse(text, (), prompt_tokens, completion_tokens)


def tool_response(
    name: str,
    arguments: dict[str, Any],
    prompt_tokens: int = 10,
    completion_tokens: int = 5,
) -> LLMResponse:
    calls = (ToolCallRequest(name, arguments),)
    return LLMResponse("", calls, prompt_tokens, completion_tokens)


class ScriptedChatModel:
    """Records every call (with a copy of the messages) and replies from a fixed list."""

    def __init__(self, responses: Sequence[LLMResponse]) -> None:
        self._responses = list(responses)
        self.calls: list[tuple[list[dict[str, Any]], list[dict[str, Any]] | None]] = []

    def chat(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None
    ) -> LLMResponse:
        self.calls.append((copy.deepcopy(messages), tools))
        if not self._responses:
            raise LLMError("ScriptedChatModel has no responses left")
        return self._responses.pop(0)
