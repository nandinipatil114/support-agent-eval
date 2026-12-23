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
- GitHub: nandinipatil114/support-agent-eval (working branch: week-1-foundation)
- Run tests with `python -m pytest` (not bare `pytest`)
- Shell commands (`cat > file << 'EOF'`) go in the Terminal tab, never the editor

## Progress checklist
- [x] Environment verified (Ollama + model + tools capability)
- [ ] Week 1: foundation (repo, DB, tools, policy engine)
  - [x] Step 1: skeleton, venv, first push
  - [x] Step 2: config, logging, SQLite schema
  - [ ] Step 3: connection helper + seed data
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

## Current file structure
src/support_agent/{__init__,config,logging_setup}.py
src/support_agent/db/{__init__.py,schema.sql}
tests/unit/{test_smoke,test_config,test_logging_setup,test_schema}.py

## Key decisions
- Grading is by final DB state, not LLM judging.
- Variants A and B use UNGUARDED write tools; only C has the policy gate.
- Scripted customer for full sweeps, LLM customer for a subset.
- src/ layout, editable install, deps added per week.
- Money is integer cents (USD). Timestamps are ISO-8601 text.
- Simulated clock: `meta.simulated_now`, read by the policy engine (no real-time dependence).
- Refunded total = SUM of 'processed' rows in `refunds`; partial refunds leave order status unchanged.
- `audit_log` records every write attempt (executed/denied/pending_approval) with the
  authenticated customer, used by the grader for violation metrics.
- Foreign keys need PRAGMA foreign_keys=ON per connection (connection helper, Step 3).
- Settings: pydantic-settings, env prefix SUPPORT_AGENT_, .env anchored at repo root.
- schema.sql is read via its file path (editable install); package-data config is needed
  before Docker/non-editable builds (Week 7).

## Dependencies
See requirements.txt (pydantic, pydantic-settings, pyyaml; dev: pytest, ruff, mypy, types-PyYAML)

## Known bugs
None.

## Next step
Step 3: db/connection.py (FK pragma, row factory, schema init) and db/seed.py
(deterministic seed data generator with fixed simulated_now).
