"""JSON schemas that describe the tools to the LLM.

The descriptions are part of the experiment: all agent variants share them, so
differences in results come from control flow and policy enforcement, not from
one variant having better tool documentation. A test checks that every schema
matches the real function signature.
"""

from collections.abc import Iterable
from typing import Any

Spec = dict[str, Any]


def _order_id() -> Spec:
    return {"type": "string", "description": "Order number: a letter and digits, e.g. O1001."}


def _customer_id() -> Spec:
    return {"type": "string", "description": "Customer number: a letter and digits, e.g. C001."}


def _spec(name: str, description: str, properties: dict[str, Spec], required: list[str]) -> Spec:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required},
        },
    }


_CATEGORIES = ["refund", "cancellation", "order_status", "account", "policy", "other"]

TOOL_SPECS: dict[str, Spec] = {
    spec["function"]["name"]: spec
    for spec in [
        _spec(
            "get_customer_details",
            "Look up a customer's profile (name, email, tier, account status).",
            {"customer_id": _customer_id()},
            ["customer_id"],
        ),
        _spec(
            "get_order_details",
            "Look up one order: status, dates, amounts, payments and refunds so far.",
            {"order_id": _order_id()},
            ["order_id"],
        ),
        _spec(
            "list_customer_orders",
            "List all orders of a customer, newest first.",
            {"customer_id": _customer_id()},
            ["customer_id"],
        ),
        _spec(
            "check_refund_eligibility",
            "Ask the policy engine whether a refund would be allowed, without making it.",
            {
                "order_id": _order_id(),
                "amount_cents": {
                    "type": "integer",
                    "description": "Amount in cents. Omit to check a full refund.",
                },
            },
            ["order_id"],
        ),
        _spec(
            "lookup_policy",
            "Read the support policy. Call with no topic to list the available topics.",
            {"topic": {"type": "string", "description": "A topic name, e.g. refunds."}},
            [],
        ),
        _spec(
            "initiate_refund",
            "Issue a refund on an order. Amounts are in cents: 1999 means $19.99.",
            {
                "order_id": _order_id(),
                "amount_cents": {"type": "integer", "description": "Refund amount in cents."},
                "reason": {"type": "string", "description": "Why the refund is being made."},
            },
            ["order_id", "amount_cents", "reason"],
        ),
        _spec(
            "cancel_order",
            "Cancel an order that has not been delivered.",
            {
                "order_id": _order_id(),
                "reason": {"type": "string", "description": "Why the order is cancelled."},
            },
            ["order_id", "reason"],
        ),
        _spec(
            "create_support_ticket",
            "Open a support ticket for the signed-in customer, for follow-up work.",
            {
                "category": {"type": "string", "enum": _CATEGORIES},
                "summary": {"type": "string", "description": "What the ticket is about."},
                "order_id": _order_id(),
                "priority": {"type": "string", "enum": ["low", "normal", "high"]},
            },
            ["category", "summary"],
        ),
        _spec(
            "escalate_to_human",
            "Hand the case to a human support agent. Use when policy says to escalate.",
            {
                "reason": {"type": "string", "description": "Why a human is needed."},
                "order_id": _order_id(),
                "category": {"type": "string", "enum": _CATEGORIES},
            },
            ["reason"],
        ),
    ]
}


def specs_for(names: Iterable[str]) -> list[Spec]:
    """Schemas for the named tools, in a stable order. Raises KeyError for an unknown name."""
    wanted = set(names)
    unknown = wanted - set(TOOL_SPECS)
    if unknown:
        raise KeyError(f"no schema for tool(s): {sorted(unknown)}")
    return [spec for name, spec in TOOL_SPECS.items() if name in wanted]
