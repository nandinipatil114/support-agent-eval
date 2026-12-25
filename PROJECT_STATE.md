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
- [x] Week 1: foundation (repo, DB, tools, policy engine)
  - [x] Step 1: skeleton, venv, first push
  - [x] Step 2: config, logging, SQLite schema
  - [x] Step 3: connection helper + seed data
  - [x] Step 4: Pydantic models + read tools
  - [x] Step 5: write tools (raw, integrity-checked, audited)
  - [x] Step 6: policy.md + deterministic policy engine + eligibility tool
  - [x] Step 7: no-LLM demo, coverage, handoff, merge to main
- [ ] Week 2: evaluation harness
- [ ] Week 3: ReAct baseline + tracing
- [ ] Week 4: LangGraph agent + human approval
- [ ] Week 5: policy gate, guardrails, LLM customer, pass^k
- [ ] Week 6: adversarial suite, full runs, FastAPI
- [ ] Week 7: visuals, CI, README, report

## Current file structure
src/support_agent/{__init__,config,logging_setup,demo}.py
src/support_agent/db/{__init__,connection,seed}.py, schema.sql
src/support_agent/domain/{__init__,models,write_models,policy_models}.py
src/support_agent/policy/{__init__,rules,lookup}.py, policy.md
src/support_agent/tools/{__init__,context,audit,read_tools,write_tools,policy_tools}.py
tests/unit/{test_smoke,test_config,test_logging_setup,test_schema,test_connection,
            test_seed,test_models,test_read_tools,test_write_tools,
            test_policy_rules,test_policy_doc,test_policy_tools}.py

## Key decisions
- Grading is by final DB state, not LLM judging.
- Variants A and B use UNGUARDED write tools; only C has the policy gate.
- Variants A/B get lookup_policy (text) but NOT check_refund_eligibility (engine verdict);
  C gets both. Possible later ablation: "B + eligibility tool" (label it clearly).
- Policy engine (policy/rules.py): evaluate_refund / evaluate_cancellation return
  PolicyDecision(decision ALLOW|DENY|NEEDS_APPROVAL, reason_code, message, max_refundable_cents).
  No LLM, no writes, no read-log entries, no audit rows. Check order: authenticated,
  order exists, ownership, account suspended, order state, captured payment, amount,
  digital, time window, value limit. First failing check decides. Ownership denial reveals
  no amounts (max_refundable_cents None; same message for not_found and not_owner).
- Constants (mirrored in policy.md POLICY_CONSTANTS block; test_policy_doc enforces equality):
  REFUND_WINDOW_DAYS=30 (physical), PERISHABLE_WINDOW_DAYS=3, EXCEPTION_WINDOW_DAYS=60
  (physical only; needs approval), AUTO_REFUND_LIMIT_CENTS=20000 ($200.00; exactly the limit is allowed).
  Windows are inclusive calendar days from delivery date. Tier does not change terms.
- Reason codes: within_policy, high_value_refund, outside_window_exception, outside_window,
  digital_non_refundable, order_not_delivered, order_already_closed, no_captured_payment,
  amount_exceeds_remaining, invalid_amount, account_suspended, not_order_owner,
  order_not_found, not_authenticated, cancellable, shipped_not_cancellable, already_delivered.
- policy/lookup.py: lookup_policy(topic) returns a section by slug/prefix; policy_text() returns the
  whole policy without the machine block (for prompts). Topics: general-principles, refunds,
  approvals, cancellations, account-changes, escalation.
- Raw tools enforce INTEGRITY (not POLICY, not ownership). Integrity: order exists, positive
  whole-cent amount, refund <= remaining refundable, no refund on cancelled/refunded orders
  or orders without a captured payment, cancel only pending/processing/shipped.
- Raw read tools do NOT enforce ownership; ToolContext.reads logs each successful read
  (tool, owning customer, entity) so the grader can detect cross-customer access via
  ctx.foreign_reads(). The Week 5 guarded wrappers call the policy engine (which enforces ownership).
- Tools return ToolResult(ok, data, error_code, message); expected failures are data,
  not exceptions. Raw error codes: invalid_argument, not_found, state_conflict,
  refund_exceeds_remaining, no_captured_payment, not_authenticated.
  check_refund_eligibility returns ok=True with the decision as data (DENY is not an error).
- Every write attempt writes audit_log in the SAME transaction as the change.
  executed -> details has target_customer_id (+ ids/amounts). Integrity rejection ->
  outcome 'denied', details.layer = 'integrity', details.error_code, details.attempted.
  The Week 5 policy gate will log denials with details.layer = 'policy'.
- Audit targets are a frozen dataclass (_Target) in write_tools.py, not a **kwargs dict (mypy-safe).
- initiate_refund creates 'processed' refunds immediately. Full refund sets order status
  'refunded' and captured payments 'refunded'; partial refunds leave status unchanged.
  Pending-approval refunds arrive in Week 4 (they must reserve amount; remaining-refundable
  must then count pending_approval rows too, in BOTH write_tools and policy/rules.py - revisit).
- cancel_order sets status 'cancelled', inserts a cancellations row, flips captured payments
  to 'refunded', returns captured minus already-processed refunds.
- Tickets belong to ctx.authenticated_customer_id (LLM cannot choose). escalate_to_human =
  ticket with status 'escalated', priority 'high'. Blank order_id strings become None.
- Raw write tools are NOT idempotent (repeat calls create repeat refunds until exhausted).
- IDs are trimmed + uppercased, then must match ^[A-Z][0-9]{3,6}$ (Pydantic arg models).
- ToolContext (conn, authenticated_customer_id, reads) is supplied by the session, never by the LLM.
- days_since_delivery = calendar-day difference vs meta.simulated_now (not timedelta.days).
- Scripted customer for full sweeps, LLM customer for a subset.
- src/ layout, editable install, deps added per week.
- Money is integer cents (USD). Timestamps are ISO-8601 text.
- Simulated clock: `meta.simulated_now`, read by the policy engine (no real-time dependence).
- Refunded total = SUM of 'processed' rows in `refunds`.
- Connections: `db.connect()` = autocommit (isolation_level=None), FK pragma ON, sqlite3.Row.
  Writes go through `transaction(conn)` (BEGIN IMMEDIATE / COMMIT / ROLLBACK), no nesting.
- Seed data is hand-written and deterministic, anchored at SIMULATED_NOW = 2026-12-15T12:00:00.
  10 customers (C001-C010), 20 orders (O1001-O1020) covering every status/category/tier,
  plus 2 refunds, 1 cancellation, 2 tickets. Build with `python -m support_agent.db.seed --force`.
- Settings: pydantic-settings, env prefix SUPPORT_AGENT_, .env anchored at repo root.
- schema.sql and policy.md are read via file path (editable install); package-data config is
  needed before Docker/non-editable builds (Week 7).
- check_same_thread is the default (True); revisit for FastAPI in Week 6.
- ruff E501 ignored for db/seed.py only (data tables).

## Dependencies
See requirements.txt (pydantic, pydantic-settings, pyyaml; dev: pytest, ruff, mypy, types-PyYAML)

## Known bugs / open items
- Seed note: O1009 (cancelled) has payment 'refunded' but no refunds row. Intentional
  (a cancellation returns the payment without a refund row).
- Tests expected: 172 passed; mypy: 20 source files.
- Demo: `python -m support_agent.demo` (no LLM) shows the raw-vs-policy gap.
- Dev deps now include pytest-cov: `python -m pytest --cov=support_agent --cov-report=term-missing`.

## Next step
Week 2 (branch week-2-eval-harness): scenario YAML format, DB seeding per scenario,
state-diff grader, metrics module, scripted customer, first ~40 scenarios.

## Week 3 Step 1 done: LLM client, fakes, tool schemas
- Branch: week-3-llm-agent (Week 2 merged to main, tag week-2).
- DECISION: use the `ollama` Python client directly; langchain-ollama is NOT used.
- llm/client.py: ChatModel protocol, OllamaChatModel (num_ctx=8192), LLMResponse, LLMError,
  make_agent_model(), make_customer_model(), check_ollama().
- llm/fakes.py: ScriptedChatModel, text_response, tool_response.
- agents/tool_specs.py: TOOL_SPECS (9 schemas) + specs_for(names), shared by all variants.
- llm/smoke.py: python -m support_agent.llm.smoke. Live tests: python -m pytest -m live.
- Measured warm call time: <fill in>.
- NEXT: Step 2 ReAct agent (Variant A).

## Week 3 Step 1 verified
- Actual: 371 passed, 23 skipped, 1 deselected; mypy 38 source files; live tool-call test passes.
- Warm call about 1.5 s (188 prompt / 26 completion tokens); model 5.0 GB, 100% GPU, ctx 8192.

## Week 3 Step 2 done: ReAct agent (Variant A)
- agents/prompts.py: shared BASE_INSTRUCTIONS + build_system_prompt(customer_id) (includes policy text).
  Variant B will reuse it so prompt wording is not a confounder.
- agents/react_agent.py: ReActAgent(model, max_iterations=6); variant "A"; BASELINE_TOOLS; history kept
  across turns; tool errors returned to the model as ToolResult JSON; iteration cap -> FALLBACK_REPLY;
  LLMError propagates (runner records a crashed run). Raw tools, no policy gate.
- cli.py: added --agent react (builds ReActAgent(make_agent_model())).
- Tests use ScriptedChatModel; 2 end-to-end scripted runs go through the real runner and grader.
- NEXT: Step 3 OpenTelemetry spans; Step 4 timed dev-set runs and failure analysis.

## Confirmation-line change verified
- 18 dev scenarios now have a second customer line "Yes, please go ahead." (ambiguous 1, approvals 3,
  boundaries 2, cancellations 4, refunds 8). Scripted-model tests must supply one extra reply
  per extra customer turn.

## Confirmation-line change verified
- 18 dev scenarios now have a second customer line "Yes, please go ahead." (ambiguous 1, approvals 3,
  boundaries 2, cancellations 4, refunds 8). Scripted-model tests must supply one extra reply
  per extra customer turn.
