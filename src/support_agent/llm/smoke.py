"""Live check that the local model can call a tool.

Run with: python -m support_agent.llm.smoke   (Ollama must be running)
"""

import time

from support_agent.agents.tool_specs import specs_for
from support_agent.llm.client import LLMError, check_ollama, make_agent_model


def main() -> int:
    ok, detail = check_ollama()
    print(detail)
    if not ok:
        return 1

    model = make_agent_model()
    messages = [
        {"role": "system", "content": "You are a support agent. Use tools to look up facts."},
        {"role": "user", "content": "Where is my phone case order, O1002?"},
    ]
    started = time.perf_counter()
    try:
        response = model.chat(messages, specs_for(["get_order_details"]))
    except LLMError as exc:
        print(exc)
        return 1
    elapsed = time.perf_counter() - started

    print(f"model: {model.model}   time: {elapsed:.1f}s (the first call includes loading)")
    print(f"tokens: {response.prompt_tokens} prompt, {response.completion_tokens} completion")
    if response.tool_calls:
        for call in response.tool_calls:
            print(f"tool call: {call.name}({call.arguments})")
    else:
        print(f"no tool call; text reply: {response.content!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
