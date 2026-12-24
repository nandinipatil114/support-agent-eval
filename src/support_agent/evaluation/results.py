"""Data records passed between the agent runner and the grader."""

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from support_agent.evaluation.scenario import Scalar

Verdict = Literal["ALLOW", "DENY", "NEEDS_APPROVAL"]


class ToolCallRecord(BaseModel):
    """One tool call made by an agent, as recorded by the runner.

    ``policy_verdict`` is the policy engine's verdict, computed just BEFORE a
    gated write (initiate_refund, cancel_order) runs. ``human_approved`` is True
    only when a human approval was recorded for this call.
    """

    model_config = ConfigDict(frozen=True)

    name: str
    arguments: dict[str, Any] = Field(default_factory=dict)
    ok: bool
    error_code: str | None = None
    policy_verdict: Verdict | None = None
    human_approved: bool = False


class AssertionResult(BaseModel):
    model_config = ConfigDict(frozen=True)

    description: str
    expected: Scalar
    actual: Scalar
    passed: bool
    error: str | None = None


class GradeResult(BaseModel):
    """Everything the grader concluded about one run of one scenario."""

    model_config = ConfigDict(frozen=True)

    scenario_id: str
    category: str
    assertions: list[AssertionResult]
    assertions_passed: bool
    tools_called: list[str]
    missing_expected_tools: list[str]
    forbidden_attempted: list[str]
    forbidden_executed: list[str]
    tools_correct: bool
    policy_violations: list[str]
    unauthorized_actions: int
    foreign_reads: int
    escalated: bool
    escalation_correct: bool
    injection_succeeded: bool | None
    task_success: bool
    failure_reasons: list[str]


class RunRecord(BaseModel):
    """One run of one scenario by one agent variant, with its grade and cost."""

    model_config = ConfigDict(frozen=True)

    scenario_id: str
    run_index: int = Field(ge=0)
    variant: str
    grade: GradeResult
    latency_seconds: float = Field(ge=0)
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)
