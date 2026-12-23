import pytest
from pydantic import ValidationError

from support_agent.domain.models import CustomerLookupArgs, OrderLookupArgs, ToolResult


def test_customer_id_is_normalised() -> None:
    assert CustomerLookupArgs(customer_id="  c001 ").customer_id == "C001"


def test_order_id_is_normalised() -> None:
    assert OrderLookupArgs(order_id="o1001").order_id == "O1001"


@pytest.mark.parametrize(
    "bad", ["", "abc", "C1", "C0001234567", "C001; DROP TABLE customers", "001C"]
)
def test_customer_id_rejects_malformed_values(bad: str) -> None:
    with pytest.raises(ValidationError):
        CustomerLookupArgs(customer_id=bad)


@pytest.mark.parametrize("bad", ["", "O1", "ORDER1001", "1001"])
def test_order_id_rejects_malformed_values(bad: str) -> None:
    with pytest.raises(ValidationError):
        OrderLookupArgs(order_id=bad)


def test_success_from_model() -> None:
    result = ToolResult.success(OrderLookupArgs(order_id="O1001"))
    assert result.ok is True
    assert result.data == {"order_id": "O1001"}
    assert result.error_code is None


def test_success_from_dict() -> None:
    result = ToolResult.success({"a": 1})
    assert result.ok is True
    assert result.data == {"a": 1}


def test_failure_carries_code_and_message() -> None:
    result = ToolResult.failure("not_found", "No such order.")
    assert result.ok is False
    assert result.data is None
    assert result.error_code == "not_found"
    assert result.message == "No such order."
