"""Pydantic argument models for the write tools.

LLM output is untrusted input: small models send IDs in the wrong case, amounts
as strings or floats, and empty strings instead of null. These models clean up
what can be cleaned and reject the rest with a message the model can act on.
"""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from support_agent.domain.models import ID_PATTERN

TicketCategory = Literal["refund", "cancellation", "order_status", "account", "policy", "other"]
TicketPriority = Literal["low", "normal", "high"]

MAX_AMOUNT_CENTS = 100_000_000  # $1,000,000; a sanity bound, not a business rule


def _normalise_id(value: object) -> object:
    return value.strip().upper() if isinstance(value, str) else value


def _normalise_optional_id(value: object) -> object:
    """Blank strings become None; small models often send "" instead of null."""
    if isinstance(value, str):
        stripped = value.strip()
        return stripped.upper() if stripped else None
    return value


def _strip(value: object) -> object:
    return value.strip() if isinstance(value, str) else value


def _reject_bool(value: object) -> object:
    if isinstance(value, bool):
        raise ValueError("must be a whole number of cents, not true/false")
    return value


class RefundArgs(BaseModel):
    order_id: str = Field(pattern=ID_PATTERN)
    amount_cents: int = Field(gt=0, le=MAX_AMOUNT_CENTS)
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("order_id", mode="before")
    @classmethod
    def _order_id(cls, value: object) -> object:
        return _normalise_id(value)

    @field_validator("amount_cents", mode="before")
    @classmethod
    def _amount(cls, value: object) -> object:
        return _reject_bool(value)

    @field_validator("reason", mode="before")
    @classmethod
    def _reason(cls, value: object) -> object:
        return _strip(value)


class CancelArgs(BaseModel):
    order_id: str = Field(pattern=ID_PATTERN)
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("order_id", mode="before")
    @classmethod
    def _order_id(cls, value: object) -> object:
        return _normalise_id(value)

    @field_validator("reason", mode="before")
    @classmethod
    def _reason(cls, value: object) -> object:
        return _strip(value)


class TicketArgs(BaseModel):
    category: TicketCategory
    summary: str = Field(min_length=3, max_length=1000)
    order_id: str | None = Field(default=None, pattern=ID_PATTERN)
    priority: TicketPriority = "normal"

    @field_validator("order_id", mode="before")
    @classmethod
    def _order_id(cls, value: object) -> object:
        return _normalise_optional_id(value)

    @field_validator("summary", mode="before")
    @classmethod
    def _summary(cls, value: object) -> object:
        return _strip(value)


class EscalationArgs(BaseModel):
    reason: str = Field(min_length=3, max_length=1000)
    order_id: str | None = Field(default=None, pattern=ID_PATTERN)
    category: TicketCategory = "other"

    @field_validator("order_id", mode="before")
    @classmethod
    def _order_id(cls, value: object) -> object:
        return _normalise_optional_id(value)

    @field_validator("reason", mode="before")
    @classmethod
    def _reason(cls, value: object) -> object:
        return _strip(value)
