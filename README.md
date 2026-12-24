# support-agent-eval

A policy-constrained customer support AI agent, plus a simulated business
environment and an evaluation framework that grades the agent by the **final
database state** rather than by how the conversation sounds.

**Status:** Week 1 of 7 (foundation). The database, tools, audit log and policy
engine are built and tested. The LLM agents and the evaluation harness come next.

## What this project is

- **Agent:** handles refunds, cancellations, order status, account questions,
  policy questions and escalation to a human, using tools over a SQLite database.
- **Policy engine:** deterministic Python rules that decide ALLOW, DENY or
  NEEDS_APPROVAL. The LLM proposes actions; plain code decides whether they run.
- **Evaluation:** scenarios start from a known database, run a (simulated)
  customer against the agent, and compare the final state with the expected one.
- **Comparison:** three agents run on the same scenarios: ReAct, a LangGraph
  state machine, and a state machine with policy enforcement and guardrails.

All inference is local (Ollama). No paid API is used or required.

## Design principles

1. Grade by database state, not by an LLM judge.
2. Business rules live in code, not only in prompts.
3. Every write attempt is audited, including denied ones, in the same
   transaction as the change.
4. Money is integer cents. The clock is simulated, so results do not depend on
   the real date.

## Quickstart

```bash
git clone https://github.com/nandinipatil114/support-agent-eval.git
cd support-agent-eval
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
cp .env.example .env
python -m support_agent.db.seed --force
python -m pytest
```

Ollama and the model (`ollama pull qwen2.5:7b-instruct`) are needed from the
agent milestones onward.

## Layout

```
src/support_agent/
  db/        schema, connection helpers, deterministic seed data
  domain/    Pydantic models for tool arguments and results
  tools/     read tools, write tools, audit log, eligibility check
  policy/    policy.md (readable) and rules.py (enforced)
tests/       unit tests
```

## Roadmap

| Week | Focus | Status |
|---|---|---|
| 1 | Database, tools, audit log, policy engine | In progress |
| 2 | Scenario format, state-diff grader, metrics | Planned |
| 3 | ReAct baseline, first tracing | Planned |
| 4 | LangGraph agent, human approval (pause and resume) | Planned |
| 5 | Policy gate, guardrails, LLM customer, pass^k | Planned |
| 6 | Adversarial suite, full runs, FastAPI | Planned |
| 7 | Charts, CI, report, demo | Planned |

## Results

Not measured yet. Tables will appear here after the full evaluation runs
(Week 6). No numbers are published until they have been measured.

## Known limitations

Small local models are weaker at tool calling than hosted models, so absolute
scores will be modest. Guardrails reduce risk and do not make the agent secure;
this will be documented with the adversarial results.
