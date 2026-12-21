# PROJECT_STATE

## Objective
Policy-constrained support agent (refunds, cancellations, order status, account
info, policy questions, escalation) on a SQLite business simulation, with a
state-based evaluation harness comparing three agents:
A = ReAct, B = LangGraph state machine, C = state machine + policy gate + guardrails.
All inference is local (Ollama). No paid APIs.

## Environment
- MacBook Air M3, 16 GB, macOS 15.6.1, Python 3.11.9
- Ollama model: qwen2.5:7b-instruct (Q4_K_M, supports tools)
- IDE: PyCharm, venv at `.venv/`
- GitHub: nandinipatil114/support-agent-eval
- Run tests with `python -m pytest` (not bare `pytest`)

## Progress checklist
- [x] Environment verified (Ollama + model + tools capability)
- [ ] Week 1: foundation (repo, DB, tools, policy engine)
  - [x] Step 1: skeleton, venv, first push
  - [ ] Step 2: config, logging, SQLite schema
  - [ ] Step 3: seed data
  - [ ] Step 4: Pydantic models + read tools
  - [ ] Step 5: write tools
  - [ ] Step 6: policy.md + policy engine
  - [ ] Step 7: tests + handoff
- [ ] Week 2: evaluation harness
- [ ] Week 3: ReAct baseline + tracing
- [ ] Week 4: LangGraph agent + human approval
- [ ] Week 5: policy gate, guardrails, LLM customer, pass^k
- [ ] Week 6: adversarial suite, full runs, FastAPI
- [ ] Week 7: visuals, CI, README, report

## Key decisions
- Grading is by final DB state, not LLM judging.
- Variants A and B use UNGUARDED write tools; only C has the policy gate.
- Scripted customer for full sweeps, LLM customer for a subset.
- src/ layout, editable install, deps added per week.

## Dependencies
See requirements.txt (pydantic, pydantic-settings, pyyaml; dev: pytest, ruff, mypy, types-PyYAML)

## Known bugs
None.

## Next step
Step 2: config.py, logging_setup.py, db/schema.sql.
