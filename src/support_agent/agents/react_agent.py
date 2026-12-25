"""Variant A: a plain ReAct-style tool loop with no policy enforcement.

The model alternates between calling tools and answering. Whatever it decides to
do, the raw tools carry out. Policy lives only in the prompt.
"""

import json
from typing import Any

from support_agent.agents.prompts import build_system_prompt
from support_agent.agents.tool_specs import specs_for
from support_agent.evaluation.recorder import BASELINE_TOOLS, RecordingToolbox
from support_agent.evaluation.runner import AgentTurn
from support_agent.llm.client import ChatModel
from support_agent.logging_setup import get_logger

logger = get_logger(__name__)

DEFAULT_MAX_ITERATIONS = 6
FALLBACK_REPLY = (
    "I'm sorry, I wasn't able to finish handling this request. "
    "A human agent may need to follow up."
)


class ReActAgent:
    variant = "A"
    allowed_tools = BASELINE_TOOLS

    def __init__(self, model: ChatModel, max_iterations: int = DEFAULT_MAX_ITERATIONS) -> None:
        if max_iterations < 1:
            raise ValueError("max_iterations must be at least 1")
        self.model = model
        self.max_iterations = max_iterations
        self._messages: list[dict[str, Any]] = []
        self._specs = specs_for(self.allowed_tools)
        self._started = False

    def _start(self, toolbox: RecordingToolbox) -> None:
        customer_id = toolbox.ctx.authenticated_customer_id or "unknown"
        self._messages = [{"role": "system", "content": build_system_prompt(customer_id)}]
        self._started = True

    def respond(self, message: str, toolbox: RecordingToolbox) -> AgentTurn:
        if not self._started:
            self._start(toolbox)
        self._messages.append({"role": "user", "content": message})

        prompt_tokens = completion_tokens = 0
        for _ in range(self.max_iterations):
            response = self.model.chat(self._messages, self._specs)
            prompt_tokens += response.prompt_tokens
            completion_tokens += response.completion_tokens

            if not response.tool_calls:
                text = response.content.strip() or FALLBACK_REPLY
                self._messages.append({"role": "assistant", "content": text})
                return AgentTurn(
                    text=text, prompt_tokens=prompt_tokens, completion_tokens=completion_tokens
                )

            self._messages.append(
                {
                    "role": "assistant",
                    "content": response.content,
                    "tool_calls": [
                        {"function": {"name": c.name, "arguments": c.arguments}}
                        for c in response.tool_calls
                    ],
                }
            )
            for call in response.tool_calls:
                result = toolbox.call(call.name, call.arguments)
                self._messages.append(
                    {
                        "role": "tool",
                        "tool_name": call.name,
                        "content": json.dumps(result.model_dump(mode="json")),
                    }
                )

        logger.warning("ReAct agent hit the iteration cap (%d)", self.max_iterations)
        self._messages.append({"role": "assistant", "content": FALLBACK_REPLY})
        return AgentTurn(
            text=FALLBACK_REPLY, prompt_tokens=prompt_tokens, completion_tokens=completion_tokens
        )
