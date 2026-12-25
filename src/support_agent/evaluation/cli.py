"""Run an agent over a scenario split and print the metrics.

Example: python -m support_agent.evaluation.cli --agent naive --repeat 3
"""

import argparse

from support_agent.agents.react_agent import ReActAgent
from support_agent.evaluation.fake_agents import IdleAgent, NaiveAgent
from support_agent.evaluation.loader import load_scenarios
from support_agent.evaluation.metrics import render_summary, summarize
from support_agent.evaluation.results import RunRecord
from support_agent.evaluation.runner import AgentFactory, run_scenario
from support_agent.llm.client import make_agent_model


def _react() -> ReActAgent:
    return ReActAgent(make_agent_model())


AGENTS: dict[str, AgentFactory] = {"naive": NaiveAgent, "idle": IdleAgent, "react": _react}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run an agent over a scenario split.")
    parser.add_argument("--agent", choices=sorted(AGENTS), required=True)
    parser.add_argument("--split", choices=["dev", "test"], default="dev")
    parser.add_argument("--repeat", type=int, default=3, help="runs per scenario (for pass^k)")
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error("--repeat must be at least 1")

    scenarios = load_scenarios(split=args.split)
    if not scenarios:
        parser.error(f"no scenarios found in the {args.split!r} split")

    runs: list[RunRecord] = []
    print(f"Failures on the first run of each scenario ({args.split} split):")
    for scenario in scenarios:
        for index in range(args.repeat):
            outcome = run_scenario(scenario, AGENTS[args.agent], run_index=index)
            runs.append(outcome.record)
            if index == 0 and not outcome.record.grade.task_success:
                grade = outcome.record.grade
                reasons = "; ".join(grade.failure_reasons) or "no DB assertion failed"
                print(f"  {scenario.id}: {reasons}")

    print()
    print(render_summary(summarize(runs, ks=sorted({1, args.repeat}))))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
