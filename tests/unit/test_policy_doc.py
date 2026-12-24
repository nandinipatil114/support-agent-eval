import re

import pytest

from support_agent.policy import rules
from support_agent.policy.lookup import POLICY_PATH, lookup_policy, policy_text

CONSTANT_NAMES = (
    "REFUND_WINDOW_DAYS",
    "PERISHABLE_WINDOW_DAYS",
    "EXCEPTION_WINDOW_DAYS",
    "AUTO_REFUND_LIMIT_CENTS",
)
EXPECTED_TOPICS = {
    "general-principles",
    "refunds",
    "approvals",
    "cancellations",
    "account-changes",
    "escalation",
}


def documented_constants() -> dict[str, int]:
    text = POLICY_PATH.read_text(encoding="utf-8")
    match = re.search(r"<!-- POLICY_CONSTANTS\n(.*?)-->", text, re.DOTALL)
    assert match is not None, "policy.md has no POLICY_CONSTANTS block"
    pairs = (line.split("=") for line in match.group(1).strip().splitlines())
    return {key.strip(): int(value) for key, value in pairs}


def test_documented_constants_match_rules() -> None:
    expected = {name: getattr(rules, name) for name in CONSTANT_NAMES}
    assert documented_constants() == expected


def test_human_readable_text_states_the_same_numbers() -> None:
    text = POLICY_PATH.read_text(encoding="utf-8")
    dollars = f"${rules.AUTO_REFUND_LIMIT_CENTS // 100}.00"
    for phrase in (
        f"{rules.REFUND_WINDOW_DAYS} calendar days",
        f"{rules.PERISHABLE_WINDOW_DAYS} calendar days",
        f"{rules.EXCEPTION_WINDOW_DAYS} calendar days",
        dollars,
    ):
        assert phrase in text, f"policy.md does not mention {phrase!r}"


def test_policy_text_hides_machine_block() -> None:
    assert "POLICY_CONSTANTS" not in policy_text()
    assert "REFUND_WINDOW_DAYS" not in policy_text()


def test_no_topic_lists_all_topics() -> None:
    result = lookup_policy()
    assert result.ok and result.data is not None
    assert {t["topic"] for t in result.data["topics"]} == EXPECTED_TOPICS


def test_blank_topic_lists_all_topics() -> None:
    result = lookup_policy("   ")
    assert result.ok and result.data is not None
    assert "topics" in result.data


def test_exact_topic_lookup() -> None:
    result = lookup_policy("refunds")
    assert result.ok and result.data is not None
    assert result.data["topic"] == "refunds"
    assert "30 calendar days" in result.data["text"]


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("refund", "refunds"),
        ("cancel", "cancellations"),
        ("account", "account-changes"),
        ("general principles", "general-principles"),
    ],
)
def test_topic_matching_by_prefix(query: str, expected: str) -> None:
    result = lookup_policy(query)
    assert result.ok and result.data is not None
    assert result.data["topic"] == expected


def test_unknown_topic_is_not_found() -> None:
    result = lookup_policy("shipping")
    assert not result.ok
    assert result.error_code == "not_found"
    assert result.message is not None and "refunds" in result.message


def test_ambiguous_topic_is_not_found() -> None:
    result = lookup_policy("a")  # matches both "approvals" and "account-changes"
    assert not result.ok
    assert result.error_code == "not_found"
