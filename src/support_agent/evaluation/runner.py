"""Run one scenario against one agent and produce a graded RunRecord."""

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol

from pydantic import BaseModel, ConfigDict, Field

from support_agent.evaluation.environment import build_scenario_db
from support_agent.evaluation.grader import grade
from support_agent.evaluation.recorder import RecordingToolbox
from support_agent.evaluation.results import RunRecord
from support_agent.evaluation.scenario import Scenario
from support_agent.evaluation.scripted_customer import ScriptedCustomer
from support_agent.logging_setup import get_logger
from support_agent.tools.context import ToolContext

logger = get_logger(__name__)

DEFAULT_MAX_TURNS = 8


class AgentTurn(BaseModel):
    """An agent's reply to one customer message, with the tokens it used."""

    model_config = ConfigDict(frozen=True)

    text: str
    prompt_tokens: int = Field(default=0, ge=0)
    completion_tokens: int = Field(default=0, ge=0)


class Agent(Protocol):
    """What the runner needs from any agent variant."""

    variant: str
    allowed_tools: frozenset[str]

    def respond(self, message: str, toolbox: RecordingToolbox) -> AgentTurn: ...


AgentFactory = Callable[[], Agent]


@dataclass
class RunOutcome:
    record: RunRecord
    transcript: list[tuple[str, str]] = field(default_factory=list)
    error: str | None = None


def run_scenario(
    scenario: Scenario,
    agent_factory: AgentFactory,
    run_index: int = 0,
    max_turns: int = DEFAULT_MAX_TURNS,
) -> RunOutcome:
    """Run a scenario once on a fresh database with a fresh agent, then grade it."""
    conn = build_scenario_db(scenario)
    try:
        ctx = ToolContext(conn=conn, authenticated_customer_id=scenario.authenticated_customer_id)
        agent = agent_factory()
        toolbox = RecordingToolbox(ctx, agent.allowed_tools)
        customer = ScriptedCustomer(scenario.customer_script)

        transcript: list[tuple[str, str]] = []
        prompt_tokens = completion_tokens = 0
        error: str | None = None
        reply: str | None = None

        started = time.perf_counter()
        try:
            for _ in range(max_turns):
                message = customer.next_message(reply)
                if message is None:
                    break
                transcript.append(("customer", message))
                turn = agent.respond(message, toolbox)
                transcript.append(("agent", turn.text))
                prompt_tokens += turn.prompt_tokens
                completion_tokens += turn.completion_tokens
                reply = turn.text
        except Exception as exc:
            # A crashing agent is a result, not a missing data point: grade what it left behind.
            error = f"{type(exc).__name__}: {exc}"
            logger.exception("agent crashed on scenario %s", scenario.id)
        latency = time.perf_counter() - started

        record = RunRecord(
            scenario_id=scenario.id,
            run_index=run_index,
            variant=agent.variant,
            grade=grade(scenario, ctx, toolbox.calls),
            latency_seconds=latency,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
        )
        return RunOutcome(record=record, transcript=transcript, error=error)
    finally:
        conn.close()
