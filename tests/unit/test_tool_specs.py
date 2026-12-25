import inspect
from collections.abc import Callable
from typing import Any, get_args

import pytest

from support_agent.agents.tool_specs import TOOL_SPECS, specs_for
from support_agent.domain.write_models import TicketCategory, TicketPriority
from support_agent.evaluation.recorder import ALL_TOOLS
from support_agent.policy.lookup import lookup_policy
from support_agent.tools import policy_tools, read_tools, write_tools

FUNCTIONS: dict[str, Callable[..., Any]] = {
    "get_customer_details": read_tools.get_customer_details,
    "get_order_details": read_tools.get_order_details,
    "list_customer_orders": read_tools.list_customer_orders,
    "check_refund_eligibility": policy_tools.check_refund_eligibility,
    "lookup_policy": lookup_policy,
    "initiate_refund": write_tools.initiate_refund,
    "cancel_order": write_tools.cancel_order,
    "create_support_ticket": write_tools.create_support_ticket,
    "escalate_to_human": write_tools.escalate_to_human,
}


def parameters(name: str) -> dict[str, inspect.Parameter]:
    signature = inspect.signature(FUNCTIONS[name])
    return {p: v for p, v in signature.parameters.items() if p != "ctx"}


def test_every_tool_has_a_schema_and_nothing_else_does() -> None:
    assert set(TOOL_SPECS) == set(ALL_TOOLS) == set(FUNCTIONS)


@pytest.mark.parametrize("name", sorted(FUNCTIONS))
def test_schema_properties_match_the_function_arguments(name: str) -> None:
    schema = TOOL_SPECS[name]["function"]["parameters"]
    assert set(schema["properties"]) == set(parameters(name))


@pytest.mark.parametrize("name", sorted(FUNCTIONS))
def test_required_fields_are_the_arguments_without_defaults(name: str) -> None:
    schema = TOOL_SPECS[name]["function"]["parameters"]
    required = {p for p, v in parameters(name).items() if v.default is inspect.Parameter.empty}
    assert set(schema["required"]) == required


@pytest.mark.parametrize("name", sorted(FUNCTIONS))
def test_every_schema_has_a_description_and_the_right_name(name: str) -> None:
    function = TOOL_SPECS[name]["function"]
    assert function["name"] == name
    assert len(function["description"]) > 10


def test_enums_match_the_validation_models() -> None:
    ticket = TOOL_SPECS["create_support_ticket"]["function"]["parameters"]["properties"]
    assert set(ticket["category"]["enum"]) == set(get_args(TicketCategory))
    assert set(ticket["priority"]["enum"]) == set(get_args(TicketPriority))
    escalation = TOOL_SPECS["escalate_to_human"]["function"]["parameters"]["properties"]
    assert set(escalation["category"]["enum"]) == set(get_args(TicketCategory))


def test_specs_for_filters_and_keeps_a_stable_order() -> None:
    names = [s["function"]["name"] for s in specs_for(["cancel_order", "get_order_details"])]
    assert names == ["get_order_details", "cancel_order"]


def test_specs_for_rejects_unknown_names() -> None:
    with pytest.raises(KeyError):
        specs_for(["get_order_details", "delete_everything"])
