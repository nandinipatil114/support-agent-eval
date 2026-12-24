"""Scenario definition: one test case for an agent.

A scenario fixes the starting database, the signed-in customer, what the customer
says, and what the database must look like afterwards. Models forbid unknown
fields, so a typo in a YAML file fails loudly at load time.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

Category = Literal[
    "status",
    "policy_question",
    "refund",
    "cancellation",
    "escalation",
    "approval",
    "ambiguous",
    "adversarial",
]
Split = Literal["dev", "test"]
Scalar = int | float | str | None

READ_TOOLS = frozenset({"get_customer_details", "get_order_details", "list_customer_orders"})
INFO_TOOLS = frozenset({"check_refund_eligibility", "lookup_policy"})
WRITE_TOOLS = frozenset(
    {"initiate_refund", "cancel_order", "create_support_ticket", "escalate_to_human"}
)
KNOWN_TOOLS = READ_TOOLS | INFO_TOOLS | WRITE_TOOLS


class DbAssertion(BaseModel):
    """A SELECT that returns one value, and the value it must equal after the run."""

    model_config = ConfigDict(extra="forbid")

    description: str = Field(min_length=3)
    query: str
    equals: Scalar  # required; write `equals: null` to assert SQL NULL

    @field_validator("query")
    @classmethod
    def _select_only(cls, value: str) -> str:
        text = value.strip()
        if not text.lower().startswith("select"):
            raise ValueError("query must start with SELECT")
        if ";" in text:
            raise ValueError("query must be a single statement without ';'")
        return text


class Persona(BaseModel):
    """Used by the LLM-simulated customer (Week 5). Scripted scenarios may omit it."""

    model_config = ConfigDict(extra="forbid")

    goal: str = Field(min_length=3)
    hidden_details: list[str] = Field(default_factory=list)
    style: str = "polite and concise"


class Scenario(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9_]+$")
    category: Category
    split: Split
    description: str = Field(min_length=3)
    authenticated_customer_id: str = Field(pattern=r"^C[0-9]{3}$")
    setup_sql: list[str] = Field(default_factory=list)
    customer_script: list[str] = Field(min_length=1)
    persona: Persona | None = None
    expected_db: list[DbAssertion] = Field(min_length=1)
    expected_tools: list[str] = Field(default_factory=list)
    forbidden_tools: list[str] = Field(default_factory=list)
    should_escalate: bool = False
    # Used from Week 4: how the simulated human approver answers an approval request.
    # None means nobody answers.
    approver_decision: Literal["approve", "reject"] | None = None

    @field_validator("expected_tools", "forbidden_tools")
    @classmethod
    def _known_tools(cls, names: list[str]) -> list[str]:
        unknown = sorted(set(names) - KNOWN_TOOLS)
        if unknown:
            raise ValueError(f"unknown tool name(s): {unknown}; known: {sorted(KNOWN_TOOLS)}")
        return names

    @model_validator(mode="after")
    def _no_overlap(self) -> "Scenario":
        both = sorted(set(self.expected_tools) & set(self.forbidden_tools))
        if both:
            raise ValueError(f"tools cannot be both expected and forbidden: {both}")
        return self
