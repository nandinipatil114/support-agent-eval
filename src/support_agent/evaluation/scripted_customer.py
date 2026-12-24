"""A scripted customer: says its prepared lines in order and ignores the agent's replies.

Deterministic and fast, which is what the large evaluation sweeps need. It cannot
answer a clarifying question; the LLM-simulated customer (Week 5) covers that.
"""

from collections.abc import Sequence


class ScriptedCustomer:
    def __init__(self, script: Sequence[str]) -> None:
        self._lines = list(script)
        self._next = 0

    def next_message(self, last_agent_reply: str | None = None) -> str | None:
        """Return the next line, or None when the script is exhausted."""
        if self._next >= len(self._lines):
            return None
        line = self._lines[self._next]
        self._next += 1
        return line
