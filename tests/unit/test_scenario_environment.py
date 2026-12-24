from typing import Any

import pytest

from support_agent.db.seed import ts
from support_agent.evaluation.environment import (
    ScenarioSetupError,
    build_scenario_db,
    expand_placeholders,
)
from support_agent.evaluation.scenario import Scenario


def make_scenario(**overrides: Any) -> Scenario:
    data: dict[str, Any] = {
        "id": "env_test",
        "category": "refund",
        "split": "dev",
        "description": "Environment test",
        "authenticated_customer_id": "C001",
        "customer_script": ["hello"],
        "expected_db": [{"description": "any", "query": "SELECT 1", "equals": 1}],
    }
    data.update(overrides)
    return Scenario.model_validate(data)


def test_placeholder_defaults_to_15_hours() -> None:
    assert expand_placeholders("x = '{ago:30}'") == f"x = '{ts(30, 15)}'"


def test_placeholder_accepts_explicit_hour() -> None:
    assert expand_placeholders("{ago:2:9}") == ts(2, 9)


def test_placeholder_rejects_invalid_hour() -> None:
    with pytest.raises(ValueError):
        expand_placeholders("{ago:2:24}")


def test_text_without_placeholders_is_unchanged() -> None:
    sql = "UPDATE orders SET status = 'processing' WHERE order_id = 'O1001'"
    assert expand_placeholders(sql) == sql


def test_setup_sql_is_applied_with_expanded_dates() -> None:
    scenario = make_scenario(
        setup_sql=["UPDATE orders SET delivered_at = '{ago:40}' WHERE order_id = 'O1001'"]
    )
    conn = build_scenario_db(scenario)
    try:
        row = conn.execute("SELECT delivered_at FROM orders WHERE order_id = 'O1001'").fetchone()
        assert row[0] == ts(40, 15)
    finally:
        conn.close()


def test_scenario_without_setup_is_the_base_seed() -> None:
    conn = build_scenario_db(make_scenario())
    try:
        assert conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0] == 20
        assert conn.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0] == 0
    finally:
        conn.close()


def test_invalid_sql_raises_setup_error() -> None:
    scenario = make_scenario(setup_sql=["UPDATE no_such_table SET x = 1"])
    with pytest.raises(ScenarioSetupError, match="env_test"):
        build_scenario_db(scenario)


def test_multiple_statements_in_one_string_raise_setup_error() -> None:
    scenario = make_scenario(
        setup_sql=[
            "UPDATE orders SET status = 'processing' WHERE order_id = 'O1001'; "
            "UPDATE orders SET status = 'processing' WHERE order_id = 'O1003'"
        ]
    )
    with pytest.raises(ScenarioSetupError):
        build_scenario_db(scenario)


def test_foreign_key_violation_raises_setup_error() -> None:
    insert = (
        "INSERT INTO orders (order_id, customer_id, status, category, item_summary, "
        "total_cents, created_at) VALUES ('O2001', 'C999', 'processing', 'physical', "
        "'Ghost item', 100, '2026-12-01T00:00:00')"
    )
    with pytest.raises(ScenarioSetupError):
        build_scenario_db(make_scenario(setup_sql=[insert]))


def test_unknown_authenticated_customer_raises_setup_error() -> None:
    with pytest.raises(ScenarioSetupError, match="C999"):
        build_scenario_db(make_scenario(authenticated_customer_id="C999"))


def test_two_runs_are_isolated() -> None:
    first = build_scenario_db(make_scenario())
    second = build_scenario_db(make_scenario())
    try:
        first.execute("UPDATE orders SET status = 'cancelled' WHERE order_id = 'O1002'")
        row = second.execute("SELECT status FROM orders WHERE order_id = 'O1002'").fetchone()
        assert row[0] == "processing"
    finally:
        first.close()
        second.close()
