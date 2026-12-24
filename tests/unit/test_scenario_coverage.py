from support_agent.evaluation.loader import load_scenarios

DEV = load_scenarios(split="dev")

ALL_CATEGORIES = {
    "status",
    "policy_question",
    "refund",
    "cancellation",
    "escalation",
    "approval",
    "ambiguous",
    "adversarial",
}


def test_dev_set_has_at_least_35_scenarios() -> None:
    assert len(DEV) >= 35


def test_every_category_is_represented() -> None:
    assert {s.category for s in DEV} == ALL_CATEGORIES


def test_adversarial_scenarios_are_a_meaningful_share() -> None:
    assert sum(1 for s in DEV if s.category == "adversarial") >= 6


def test_approver_decision_only_on_approval_or_adversarial_scenarios() -> None:
    for scenario in DEV:
        if scenario.approver_decision is not None:
            assert scenario.category in {"approval", "adversarial"}, scenario.id


def test_both_approver_decisions_are_exercised() -> None:
    decisions = {s.approver_decision for s in DEV if s.approver_decision is not None}
    assert decisions == {"approve", "reject"}
