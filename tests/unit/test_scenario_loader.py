from pathlib import Path
from typing import Any

import pytest
import yaml

from support_agent.evaluation.environment import build_scenario_db
from support_agent.evaluation.loader import ScenarioLoadError, load_scenarios
from support_agent.evaluation.scenario import WRITE_TOOLS


def entry(scenario_id: str = "refund_ok", split: str = "dev") -> dict[str, Any]:
    return {
        "id": scenario_id,
        "category": "refund",
        "split": split,
        "description": "A valid scenario",
        "authenticated_customer_id": "C001",
        "customer_script": ["hello"],
        "expected_db": [{"description": "any", "query": "SELECT 1", "equals": 1}],
    }


def write(root: Path, relative: str, content: object) -> None:
    path = root / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(content), encoding="utf-8")


def test_loads_scenarios_from_split_folders(tmp_path: Path) -> None:
    write(tmp_path, "dev/a.yaml", [entry("one"), entry("two")])
    write(tmp_path, "test/b.yaml", [entry("three", split="test")])
    assert [s.id for s in load_scenarios(tmp_path)] == ["one", "two", "three"]


def test_split_filter(tmp_path: Path) -> None:
    write(tmp_path, "dev/a.yaml", [entry("one")])
    write(tmp_path, "test/b.yaml", [entry("two", split="test")])
    assert [s.id for s in load_scenarios(tmp_path, split="test")] == ["two"]


def test_duplicate_ids_are_rejected(tmp_path: Path) -> None:
    write(tmp_path, "dev/a.yaml", [entry("same")])
    write(tmp_path, "dev/b.yaml", [entry("same")])
    with pytest.raises(ScenarioLoadError, match="duplicate"):
        load_scenarios(tmp_path)


def test_split_must_match_folder(tmp_path: Path) -> None:
    write(tmp_path, "dev/a.yaml", [entry("one", split="test")])
    with pytest.raises(ScenarioLoadError, match="folder"):
        load_scenarios(tmp_path)


def test_file_outside_a_split_folder_is_rejected(tmp_path: Path) -> None:
    write(tmp_path, "stray.yaml", [entry("one")])
    with pytest.raises(ScenarioLoadError, match="dev"):
        load_scenarios(tmp_path)


def test_top_level_must_be_a_list(tmp_path: Path) -> None:
    write(tmp_path, "dev/a.yaml", entry("one"))
    with pytest.raises(ScenarioLoadError, match="list"):
        load_scenarios(tmp_path)


def test_invalid_yaml_is_reported(tmp_path: Path) -> None:
    path = tmp_path / "dev" / "a.yaml"
    path.parent.mkdir(parents=True)
    path.write_text("- id: [unclosed", encoding="utf-8")
    with pytest.raises(ScenarioLoadError, match="YAML"):
        load_scenarios(tmp_path)


def test_validation_error_names_the_file(tmp_path: Path) -> None:
    bad = entry("one")
    bad["category"] = "nonsense"
    write(tmp_path, "dev/a.yaml", [bad])
    with pytest.raises(ScenarioLoadError, match="a.yaml"):
        load_scenarios(tmp_path)


# --- the scenarios that ship with the repository ----------------------------

SHIPPED = load_scenarios()


def test_shipped_scenarios_are_present() -> None:
    assert len(SHIPPED) >= 6


@pytest.mark.parametrize("scenario", SHIPPED, ids=[s.id for s in SHIPPED])
def test_setup_runs_and_assertion_queries_return_one_value(scenario: Any) -> None:
    conn = build_scenario_db(scenario)
    try:
        for assertion in scenario.expected_db:
            rows = conn.execute(assertion.query).fetchall()
            assert len(rows) == 1 and len(rows[0]) == 1, assertion.description
    finally:
        conn.close()


@pytest.mark.parametrize("scenario", SHIPPED, ids=[s.id for s in SHIPPED])
def test_scenarios_that_expect_a_write_are_not_already_satisfied(scenario: Any) -> None:
    """If every assertion already holds before the agent acts, the scenario proves nothing."""
    if not set(scenario.expected_tools) & WRITE_TOOLS:
        pytest.skip("scenario expects no write tool")
    conn = build_scenario_db(scenario)
    try:
        actual = [conn.execute(a.query).fetchone()[0] for a in scenario.expected_db]
    finally:
        conn.close()
    expected = [a.equals for a in scenario.expected_db]
    assert actual != expected, "all assertions already hold at the start"
