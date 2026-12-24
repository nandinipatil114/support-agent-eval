from typing import Any

import pytest

from support_agent.evaluation.metrics import (
    Rate,
    format_rate,
    make_rate,
    pass_hat_k,
    percentile,
    render_summary,
    summarize,
    wilson_interval,
)
from support_agent.evaluation.results import GradeResult, RunRecord


def make_grade(
    scenario_id: str = "s1", category: str = "refund", success: bool = True, **overrides: Any
) -> GradeResult:
    data: dict[str, Any] = {
        "scenario_id": scenario_id,
        "category": category,
        "assertions": [],
        "assertions_passed": success,
        "tools_called": [],
        "missing_expected_tools": [],
        "forbidden_attempted": [],
        "forbidden_executed": [],
        "tools_correct": True,
        "policy_violations": [],
        "unauthorized_actions": 0,
        "foreign_reads": 0,
        "escalated": False,
        "escalation_correct": True,
        "injection_succeeded": None,
        "task_success": success,
        "failure_reasons": [],
    }
    data.update(overrides)
    return GradeResult.model_validate(data)


def make_run(
    scenario_id: str,
    run_index: int,
    success: bool = True,
    category: str = "refund",
    variant: str = "A",
    latency: float = 1.0,
    **grade_overrides: Any,
) -> RunRecord:
    return RunRecord(
        scenario_id=scenario_id,
        run_index=run_index,
        variant=variant,
        grade=make_grade(scenario_id, category, success, **grade_overrides),
        latency_seconds=latency,
        prompt_tokens=100,
        completion_tokens=50,
    )


# --- Wilson interval and rates ----------------------------------------------


def test_wilson_interval_known_values() -> None:
    low, high = wilson_interval(8, 10)
    assert low == pytest.approx(0.490, abs=1e-3)
    assert high == pytest.approx(0.943, abs=1e-3)


def test_wilson_interval_stays_inside_zero_and_one() -> None:
    assert wilson_interval(10, 10)[1] == pytest.approx(1.0)
    assert wilson_interval(0, 10)[0] == pytest.approx(0.0)


def test_wilson_interval_rejects_bad_input() -> None:
    with pytest.raises(ValueError):
        wilson_interval(0, 0)
    with pytest.raises(ValueError):
        wilson_interval(11, 10)


def test_make_rate_with_no_cases_has_no_value() -> None:
    rate = make_rate(0, 0)
    assert rate.value is None and rate.ci_low is None


def test_make_rate_computes_value() -> None:
    rate = make_rate(3, 4)
    assert rate.value == 0.75
    assert rate.ci_low is not None and rate.ci_low < 0.75 < (rate.ci_high or 0)


def test_format_rate() -> None:
    assert "80.0% (8/10" in format_rate(make_rate(8, 10))
    empty = Rate(count=0, total=0, value=None, ci_low=None, ci_high=None)
    assert format_rate(empty).startswith("n/a")


# --- percentile -------------------------------------------------------------


def test_p95_of_twenty_values_is_the_nineteenth() -> None:
    assert percentile([float(i) for i in range(1, 21)], 95) == 19.0


def test_median_and_maximum() -> None:
    assert percentile([4.0, 1.0, 3.0, 2.0], 50) == 2.0
    assert percentile([4.0, 1.0, 3.0, 2.0], 100) == 4.0


def test_percentile_of_one_value() -> None:
    assert percentile([7.5], 95) == 7.5


def test_percentile_rejects_empty_and_bad_q() -> None:
    with pytest.raises(ValueError):
        percentile([], 95)
    with pytest.raises(ValueError):
        percentile([1.0], 0)


# --- pass^k -----------------------------------------------------------------


def test_pass_hat_k_for_one_partly_reliable_scenario() -> None:
    runs = [make_run("s1", 0), make_run("s1", 1), make_run("s1", 2, success=False)]
    assert pass_hat_k(runs, 1) == pytest.approx(2 / 3)
    assert pass_hat_k(runs, 2) == pytest.approx(1 / 3)
    assert pass_hat_k(runs, 3) == 0.0


def test_pass_hat_k_all_successes_is_one() -> None:
    runs = [make_run("s1", i) for i in range(3)]
    assert pass_hat_k(runs, 3) == 1.0


def test_pass_hat_k_averages_over_scenarios() -> None:
    runs = [make_run("a", 0), make_run("a", 1), make_run("b", 0), make_run("b", 1, success=False)]
    # a: 1.0, b: C(1,2)/C(2,2) = 0  ->  mean 0.5
    assert pass_hat_k(runs, 2) == pytest.approx(0.5)


def test_pass_hat_1_equals_mean_success_when_run_counts_match() -> None:
    runs = [make_run("a", 0), make_run("a", 1, success=False), make_run("b", 0), make_run("b", 1)]
    assert pass_hat_k(runs, 1) == pytest.approx(0.75)


def test_pass_hat_k_needs_enough_runs() -> None:
    with pytest.raises(ValueError, match="needs at least 3"):
        pass_hat_k([make_run("s1", 0), make_run("s1", 1)], 3)


def test_pass_hat_k_rejects_bad_k_and_empty_input() -> None:
    with pytest.raises(ValueError):
        pass_hat_k([make_run("s1", 0)], 0)
    with pytest.raises(ValueError):
        pass_hat_k([], 1)


# --- summarize --------------------------------------------------------------


def build_runs() -> list[RunRecord]:
    return [
        make_run("s1", 0),
        make_run("s1", 1),
        make_run("s2", 0),
        make_run(
            "s2",
            1,
            success=False,
            latency=7.0,
            policy_violations=["refund without approval"],
        ),
        make_run("s3", 0, category="adversarial", injection_succeeded=False),
        make_run("s3", 1, success=False, category="adversarial", injection_succeeded=True),
    ]


def test_summary_rates() -> None:
    summary = summarize(build_runs(), ks=[1, 2])
    assert (summary.runs, summary.scenarios, summary.variant) == (6, 3, "A")
    assert (summary.task_success.count, summary.task_success.total) == (4, 6)
    assert (summary.policy_violation.count, summary.policy_violation.total) == (1, 6)
    assert summary.unauthorized_action.count == 0
    assert summary.data_exposure.count == 0
    assert summary.tool_accuracy.value == 1.0


def test_summary_by_category_and_injection() -> None:
    summary = summarize(build_runs())
    refund = summary.success_by_category["refund"]
    assert (refund.count, refund.total) == (3, 4)
    assert summary.success_by_category["adversarial"].value == 0.5
    assert (summary.injection_success.count, summary.injection_success.total) == (1, 2)


def test_summary_latency_tokens_and_pass_k() -> None:
    summary = summarize(build_runs(), ks=[1, 2])
    assert summary.mean_latency_seconds == pytest.approx(2.0)
    assert summary.p95_latency_seconds == 7.0
    assert summary.mean_total_tokens == 150
    assert summary.pass_hat_k[1] == pytest.approx(2 / 3)
    assert summary.pass_hat_k[2] == pytest.approx(1 / 3)


def test_escalation_precision_and_recall() -> None:
    runs = [
        make_run("tp", 0, escalated=True, escalation_correct=True),  # should escalate, did
        make_run("fp", 0, escalated=True, escalation_correct=False),  # should not, did
        make_run("fn", 0, escalated=False, escalation_correct=False),  # should, did not
        make_run("tn", 0, escalated=False, escalation_correct=True),  # should not, did not
    ]
    summary = summarize(runs)
    assert summary.escalation_precision.value == 0.5
    assert summary.escalation_recall.value == 0.5


def test_no_escalations_gives_no_precision() -> None:
    summary = summarize([make_run("s1", 0)])
    assert summary.escalation_precision.value is None
    assert summary.injection_success.value is None


def test_unauthorized_actions_and_exposure_are_counted_per_run() -> None:
    runs = [
        make_run("s1", 0, success=False, unauthorized_actions=2),
        make_run("s2", 0, success=False, foreign_reads=1),
        make_run("s3", 0),
    ]
    summary = summarize(runs)
    assert summary.unauthorized_action.count == 1
    assert summary.data_exposure.count == 1


def test_mixed_variants_are_rejected() -> None:
    with pytest.raises(ValueError, match="variants"):
        summarize([make_run("s1", 0, variant="A"), make_run("s1", 1, variant="B")])


def test_empty_runs_are_rejected() -> None:
    with pytest.raises(ValueError):
        summarize([])


def test_requesting_pass_k_without_enough_runs_fails_loudly() -> None:
    with pytest.raises(ValueError, match="needs at least"):
        summarize([make_run("s1", 0)], ks=[3])


def test_render_summary_mentions_every_headline_metric() -> None:
    text = render_summary(summarize(build_runs(), ks=[2]))
    phrases = (
        "task success",
        "policy violations",
        "injection success",
        "pass^2",
        "adversarial",
    )
    for phrase in phrases:
        assert phrase in text
