"""Pydantic models shared by the tools, policy engine, agents and evaluation harness.

Timestamps stay as ISO-8601 strings (as stored in SQLite). Money is integer cents.
"""

from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator

Tier = Literal["standard", "gold", "platinum"]
AccountStatus = Literal["active", "suspended"]
OrderStatus = Literal["pending", "processing", "shipped", "delivered", "cancelled", "refunded"]
OrderCategory = Literal["physical", "digital", "perishable"]
PaymentMethod = Literal["card", "upi", "wallet", "cod"]
PaymentStatus = Literal["captured", "failed", "refunded"]
RefundStatus = Literal["pending_approval", "processed", "rejected"]

# One letter followed by 3-6 digits, e.g. C001 or O1001.
ID_PATTERN = r"^[A-Z][0-9]{3,6}$"


def _normalise_id(value: object) -> object:
    """Trim and uppercase string IDs; leave other types for validation to reject."""
    return value.strip().upper() if isinstance(value, str) else value


class CustomerLookupArgs(BaseModel):
    """Validated arguments for tools that look up a customer."""

    customer_id: str = Field(pattern=ID_PATTERN)

    @field_validator("customer_id", mode="before")
    @classmethod
    def _normalise(cls, value: object) -> object:
        return _normalise_id(value)


class OrderLookupArgs(BaseModel):
    """Validated arguments for tools that look up an order."""

    order_id: str = Field(pattern=ID_PATTERN)

    @field_validator("order_id", mode="before")
    @classmethod
    def _normalise(cls, value: object) -> object:
        return _normalise_id(value)


class Customer(BaseModel):
    model_config = ConfigDict(frozen=True)

    customer_id: str
    name: str
    email: str
    phone: str | None
    tier: Tier
    account_status: AccountStatus
    created_at: str


class PaymentRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    payment_id: str
    amount_cents: int
    method: PaymentMethod
    status: PaymentStatus
    paid_at: str | None


class RefundRecord(BaseModel):
    model_config = ConfigDict(frozen=True)

    refund_id: int
    amount_cents: int
    reason: str
    status: RefundStatus
    created_at: str


class OrderSummary(BaseModel):
    """One line of an order listing."""

    model_config = ConfigDict(frozen=True)

    order_id: str
    status: OrderStatus
    category: OrderCategory
    item_summary: str
    total_cents: int
    created_at: str


class OrderDetails(BaseModel):
    """Everything the agent may know about one order."""

    model_config = ConfigDict(frozen=True)

    order_id: str
    customer_id: str
    status: OrderStatus
    category: OrderCategory
    item_summary: str
    total_cents: int
    currency: str
    created_at: str
    shipped_at: str | None
    delivered_at: str | None
    days_since_delivery: int | None
    payments: list[PaymentRecord]
    refunds: list[RefundRecord]
    refunded_cents: int
    unrefunded_cents: int


class ToolResult(BaseModel):
    """What every tool returns. Expected failures are data, not exceptions."""

    ok: bool
    data: dict[str, Any] | None = None
    error_code: str | None = None
    message: str | None = None

    @classmethod
    def success(cls, data: BaseModel | dict[str, Any]) -> Self:
        payload = data.model_dump(mode="json") if isinstance(data, BaseModel) else data
        return cls(ok=True, data=payload)

    @classmethod
    def failure(cls, error_code: str, message: str) -> Self:
        return cls(ok=False, error_code=error_code, message=message)
