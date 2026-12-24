"""Lets the agent read the policy document, one section at a time.

The machine-readable constants block (an HTML comment) is stripped, so the
agent only sees the human-readable policy.
"""

import re
from functools import lru_cache
from pathlib import Path

from support_agent.domain.models import ToolResult

POLICY_PATH = Path(__file__).parent / "policy.md"
_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


@lru_cache
def _sections() -> dict[str, tuple[str, str]]:
    """Map topic slug -> (title, section text). The preamble before the first ## is dropped."""
    text = _COMMENT.sub("", POLICY_PATH.read_text(encoding="utf-8"))
    sections: dict[str, tuple[str, str]] = {}
    for chunk in re.split(r"(?m)^## ", text)[1:]:
        title, _, body = chunk.partition("\n")
        title = title.strip()
        sections[_slug(title)] = (title, f"## {title}\n{body}".strip())
    return sections


def policy_text() -> str:
    """The whole policy without the machine-readable block, for use in prompts."""
    return _COMMENT.sub("", POLICY_PATH.read_text(encoding="utf-8")).strip()


def _topic_list() -> list[dict[str, str]]:
    return [{"topic": slug, "title": title} for slug, (title, _) in _sections().items()]


def lookup_policy(topic: str | None = None) -> ToolResult:
    """Return one policy section, or the list of topics when no topic is given."""
    wanted = _slug(str(topic)) if topic is not None else ""
    sections = _sections()
    if not wanted:
        return ToolResult.success({"topics": _topic_list()})

    if wanted in sections:
        key = wanted
    else:
        matches = [k for k in sections if k.startswith(wanted) or wanted.startswith(k)]
        if len(matches) != 1:
            names = ", ".join(sections)
            return ToolResult.failure(
                "not_found", f"No single policy topic matches {topic!r}. Available topics: {names}."
            )
        key = matches[0]

    title, text = sections[key]
    return ToolResult.success({"topic": key, "title": title, "text": text})
