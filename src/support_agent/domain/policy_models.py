"""Pydantic models for the policy engine and the eligibility tool."""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, field_validator

from support_agent.domain.models import ID_PATTERN
from support_agent.domain.write_models import MAX_AMOUNT_CENTS


class Decision(StrEnum):
    ALLOW = "ALLOW"
    DENY = "DENY"
    NEEDS_APPROVAL = "NEEDS_APPROVAL"


class PolicyDecision(BaseModel):
    """The engine's verdict on one proposed action.

    ``max_refundable_cents`` is filled in only after ownership has been verified,
    so a denial never leaks amounts from someone else's order.
    """

    model_config = ConfigDict(frozen=True)

    decision: Decision
    reason_code: str
    message: str
    max_refundable_cents: int | None = None


class EligibilityArgs(BaseModel):
    """Arguments of check_refund_eligibility. ``amount_cents=None`` means a full refund."""

    order_id: str = Field(pattern=ID_PATTERN)
    amount_cents: int | None = Field(default=None, gt=0, le=MAX_AMOUNT_CENTS)

    @field_validator("order_id", mode="before")
    @classmethod
    def _order_id(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("amount_cents", mode="before")
    @classmethod
    def _amount(cls, value: object) -> object:
        if isinstance(value, bool):
            raise ValueError("must be a whole number of cents, not true/false")
        if isinstance(value, str) and not value.strip():
            return None  # small models often send "" instead of null
        return value
