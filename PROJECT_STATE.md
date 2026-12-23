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
- Sanity check after creating files: `grep -rn "<< 'EOF'" src tests` must print nothing

## Progress checklist
- [x] Environment verified (Ollama + model + tools capability)
- [ ] Week 1: foundation (repo, DB, tools, policy engine)
  - [x] Step 1: skeleton, venv, first push
  - [x] Step 2: config, logging, SQLite schema
  - [x] Step 3: connection helper + seed data
  - [x] Step 4: Pydantic models + read tools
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
src/support_agent/db/{__init__,connection,seed}.py, schema.sql
src/support_agent/domain/{__init__,models}.py
src/support_agent/tools/{__init__,context,read_tools}.py
tests/unit/{test_smoke,test_config,test_logging_setup,test_schema,test_connection,
            test_seed,test_models,test_read_tools}.py

## Key decisions
- Grading is by final DB state, not LLM judging.
- Variants A and B use UNGUARDED write tools; only C has the policy gate.
- Raw read tools do NOT enforce ownership; ToolContext.reads logs each successful read
  (tool, owning customer, entity) so the grader can detect cross-customer access via
  ctx.foreign_reads(). Guarded wrappers (Week 5) enforce ownership for Variant C.
- Tools return ToolResult(ok, data, error_code, message); expected failures are data,
  not exceptions. Error codes so far: invalid_argument, not_found.
- IDs are trimmed + uppercased, then must match ^[A-Z][0-9]{3,6}$ (Pydantic arg models).
- ToolContext (conn, authenticated_customer_id, reads) is supplied by the session, never by the LLM.
- days_since_delivery = calendar-day difference vs meta.simulated_now (not timedelta.days).
- Scripted customer for full sweeps, LLM customer for a subset.
- src/ layout, editable install, deps added per week.
- Money is integer cents (USD). Timestamps are ISO-8601 text.
- Simulated clock: `meta.simulated_now`, read by the policy engine (no real-time dependence).
- Refunded total = SUM of 'processed' rows in `refunds`; partial refunds leave order status unchanged.
- `audit_log` records every write attempt (executed/denied/pending_approval) with the
  authenticated customer, used by the grader for violation metrics.
- Connections: `db.connect()` = autocommit (isolation_level=None), FK pragma ON, sqlite3.Row.
  Writes go through `transaction(conn)` (BEGIN IMMEDIATE / COMMIT / ROLLBACK), no nesting.
- Seed data is hand-written and deterministic, anchored at SIMULATED_NOW = 2026-12-15T12:00:00.
  10 customers (C001-C010), 20 orders (O1001-O1020) covering every status/category/tier,
  plus 2 refunds, 1 cancellation, 2 tickets. Build with `python -m support_agent.db.seed --force`.
- Settings: pydantic-settings, env prefix SUPPORT_AGENT_, .env anchored at repo root.
- schema.sql is read via its file path (editable install); package-data config is needed
  before Docker/non-editable builds (Week 7).
- check_same_thread is the default (True); revisit for FastAPI in Week 6.
- ruff E501 ignored for db/seed.py only (data tables).

## Dependencies
See requirements.txt (pydantic, pydantic-settings, pyyaml; dev: pytest, ruff, mypy, types-PyYAML)

## Known bugs
None.

## Next step
Step 5: tools/write_tools.py (initiate_refund, cancel_order, create_support_ticket,
escalate_to_human). Raw and unguarded, atomic via transaction(), each writing an
audit_log row. check_refund_eligibility arrives with the policy engine in Step 6.
