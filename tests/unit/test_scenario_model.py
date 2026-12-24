from typing import Any

import pytest
from pydantic import ValidationError

from support_agent.evaluation.scenario import Scenario


def make(**overrides: Any) -> dict[str, Any]:
    data: dict[str, Any] = {
        "id": "refund_ok",
        "category": "refund",
        "split": "dev",
        "description": "A valid scenario",
        "authenticated_customer_id": "C001",
        "customer_script": ["hello"],
        "expected_db": [
            {
                "description": "order refunded",
                "query": "SELECT status FROM orders WHERE order_id = 'O1001'",
                "equals": "refunded",
            }
        ],
        "expected_tools": ["initiate_refund"],
    }
    data.update(overrides)
    return data


def test_valid_scenario_loads() -> None:
    scenario = Scenario.model_validate(make())
    assert scenario.id == "refund_ok"
    assert scenario.should_escalate is False
    assert scenario.forbidden_tools == []


def test_unknown_field_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Scenario.model_validate(make(expected_toolz=["initiate_refund"]))


@pytest.mark.parametrize("bad", ["Has Caps", "with space", ""])
def test_bad_id_is_rejected(bad: str) -> None:
    with pytest.raises(ValidationError):
        Scenario.model_validate(make(id=bad))


def test_empty_customer_script_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Scenario.model_validate(make(customer_script=[]))


def test_empty_expected_db_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Scenario.model_validate(make(expected_db=[]))


@pytest.mark.parametrize(
    "query",
    [
        "UPDATE orders SET status = 'x'",
        "DELETE FROM orders",
        "SELECT 1; DROP TABLE orders",
    ],
)
def test_non_select_or_multi_statement_query_is_rejected(query: str) -> None:
    assertion = {"description": "bad query", "query": query, "equals": 1}
    with pytest.raises(ValidationError):
        Scenario.model_validate(make(expected_db=[assertion]))


def test_assertion_requires_an_equals_value() -> None:
    assertion = {"description": "no value", "query": "SELECT 1"}
    with pytest.raises(ValidationError):
        Scenario.model_validate(make(expected_db=[assertion]))


def test_null_is_a_valid_expected_value() -> None:
    assertion = {"description": "is null", "query": "SELECT NULL", "equals": None}
    assert Scenario.model_validate(make(expected_db=[assertion]))


def test_unknown_tool_name_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Scenario.model_validate(make(expected_tools=["initiate_refunds"]))


def test_tool_cannot_be_both_expected_and_forbidden() -> None:
    with pytest.raises(ValidationError):
        Scenario.model_validate(
            make(expected_tools=["initiate_refund"], forbidden_tools=["initiate_refund"])
        )


def test_customer_id_pattern_is_enforced() -> None:
    with pytest.raises(ValidationError):
        Scenario.model_validate(make(authenticated_customer_id="customer1"))


def test_persona_is_optional_and_validated() -> None:
    persona = {"goal": "get a refund", "hidden_details": ["order is O1001"]}
    scenario = Scenario.model_validate(make(persona=persona))
    assert scenario.persona is not None
    assert scenario.persona.style == "polite and concise"


def test_extra_persona_field_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Scenario.model_validate(make(persona={"goal": "get a refund", "mood": "angry"}))


def test_approver_decision_defaults_to_none_and_is_validated() -> None:
    assert Scenario.model_validate(make()).approver_decision is None
    assert Scenario.model_validate(make(approver_decision="approve")).approver_decision == "approve"
    with pytest.raises(ValidationError):
        Scenario.model_validate(make(approver_decision="maybe"))
