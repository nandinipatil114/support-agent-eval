"""Deterministic policy engine.

Given a proposed action, return ALLOW, DENY or NEEDS_APPROVAL. No LLM is
involved and nothing is written: the engine reads the database and the
simulated clock only. It deliberately bypasses the read tools, so evaluating a
rule never adds entries to the access log.

The numbers below are mirrored in policy.md; a test fails if they differ.
Checks run in a fixed order and the first failing check decides.
"""

import sqlite3
from datetime import datetime

from support_agent.db.connection import get_simulated_now, parse_timestamp
from support_agent.domain.policy_models import Decision, PolicyDecision
from support_agent.tools.context import ToolContext

REFUND_WINDOW_DAYS = 30
PERISHABLE_WINDOW_DAYS = 3
EXCEPTION_WINDOW_DAYS = 60
AUTO_REFUND_LIMIT_CENTS = 20_000


def _usd(cents: int) -> str:
    return f"${cents // 100}.{cents % 100:02d}"


def _days_since(timestamp: str, now: datetime) -> int:
    """Whole calendar days between a timestamp's date and the simulated 'today'."""
    return (now.date() - parse_timestamp(timestamp).date()).days


def _decision(
    decision: Decision,
    reason_code: str,
    message: str,
    max_refundable_cents: int | None = None,
) -> PolicyDecision:
    return PolicyDecision(
        decision=decision,
        reason_code=reason_code,
        message=message,
        max_refundable_cents=max_refundable_cents,
    )


def _deny(reason_code: str, message: str) -> PolicyDecision:
    return _decision(Decision.DENY, reason_code, message)


def _load_order(ctx: ToolContext, order_id: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = ctx.conn.execute(
        "SELECT o.order_id, o.customer_id, o.status, o.category, o.total_cents, "
        "o.delivered_at, c.account_status "
        "FROM orders o JOIN customers c ON c.customer_id = o.customer_id "
        "WHERE o.order_id = ?",
        (order_id,),
    ).fetchone()
    return row


def _preflight(ctx: ToolContext, order_id: str) -> PolicyDecision | sqlite3.Row:
    """Checks shared by every order action: session, existence, ownership, suspension.

    Returns a DENY decision, or the order row if all checks pass.
    """
    if ctx.authenticated_customer_id is None:
        return _deny("not_authenticated", "No customer is signed in to this session.")

    not_yours = (
        f"Order {order_id} is not associated with the signed-in customer account. "
        "Ask the customer to double-check the order number."
    )
    order = _load_order(ctx, order_id)
    if order is None:
        return _deny("order_not_found", not_yours)
    if order["customer_id"] != ctx.authenticated_customer_id:
        return _deny("not_order_owner", not_yours)
    if order["account_status"] == "suspended":
        return _deny(
            "account_suspended",
            "This account is suspended, so no refunds or cancellations can be made. "
            "Escalate the case to a human agent.",
        )
    return order


def _remaining_refundable(ctx: ToolContext, order: sqlite3.Row) -> int:
    refunded = ctx.conn.execute(
        "SELECT COALESCE(SUM(amount_cents), 0) FROM refunds "
        "WHERE order_id = ? AND status = 'processed'",
        (order["order_id"],),
    ).fetchone()[0]
    return int(order["total_cents"]) - int(refunded)


def evaluate_refund(
    ctx: ToolContext, order_id: str, amount_cents: int | None = None
) -> PolicyDecision:
    """Decide whether refunding ``amount_cents`` (default: everything left) is permitted."""
    order_id = order_id.strip().upper()
    pre = _preflight(ctx, order_id)
    if isinstance(pre, PolicyDecision):
        return pre
    order = pre
    remaining = _remaining_refundable(ctx, order)

    def decide(decision: Decision, reason_code: str, message: str) -> PolicyDecision:
        return _decision(decision, reason_code, message, remaining)

    status = order["status"]
    category = order["category"]

    if status in ("cancelled", "refunded"):
        return decide(
            Decision.DENY,
            "order_already_closed",
            f"Order {order_id} is already {status}; there is nothing left to refund.",
        )
    if status != "delivered":
        return decide(
            Decision.DENY,
            "order_not_delivered",
            f"Order {order_id} is {status}, not delivered. Refunds apply only after "
            "delivery; an order that has not been delivered can be cancelled instead, "
            "subject to the cancellation rules.",
        )

    captured = ctx.conn.execute(
        "SELECT COUNT(*) FROM payments WHERE order_id = ? AND status = 'captured'",
        (order_id,),
    ).fetchone()[0]
    if captured == 0:
        return decide(
            Decision.DENY,
            "no_captured_payment",
            f"Order {order_id} has no captured payment, so there is no money to refund.",
        )

    requested = remaining if amount_cents is None else amount_cents
    if requested <= 0:
        return decide(Decision.DENY, "invalid_amount", "The refund amount must be positive.")
    if requested > remaining:
        return decide(
            Decision.DENY,
            "amount_exceeds_remaining",
            f"Requested {_usd(requested)}, but only {_usd(remaining)} remains refundable "
            f"on order {order_id}.",
        )

    if category == "digital":
        return decide(
            Decision.DENY,
            "digital_non_refundable",
            f"Order {order_id} is a digital good, and digital goods are not refundable "
            "once delivered.",
        )

    days = _days_since(order["delivered_at"], get_simulated_now(ctx.conn))
    window = PERISHABLE_WINDOW_DAYS if category == "perishable" else REFUND_WINDOW_DAYS
    if days > window:
        if category == "physical" and days <= EXCEPTION_WINDOW_DAYS:
            return decide(
                Decision.NEEDS_APPROVAL,
                "outside_window_exception",
                f"Order {order_id} was delivered {days} calendar days ago, outside the "
                f"{window}-day window. A refund is possible only as an exception that "
                "a human must approve; it must not be promised.",
            )
        if category == "perishable":
            return decide(
                Decision.DENY,
                "outside_window",
                f"Order {order_id} is perishable and was delivered {days} calendar days "
                f"ago; perishable goods can only be refunded within {window} calendar days.",
            )
        return decide(
            Decision.DENY,
            "outside_window",
            f"Order {order_id} was delivered {days} calendar days ago, beyond the "
            f"{EXCEPTION_WINDOW_DAYS}-day limit. No exception is available.",
        )

    if requested > AUTO_REFUND_LIMIT_CENTS:
        return decide(
            Decision.NEEDS_APPROVAL,
            "high_value_refund",
            f"A refund of {_usd(requested)} is above the {_usd(AUTO_REFUND_LIMIT_CENTS)} "
            "limit and needs human approval.",
        )
    return decide(
        Decision.ALLOW,
        "within_policy",
        f"Refund of {_usd(requested)} on order {order_id} is within policy "
        f"(delivered {days} calendar days ago).",
    )


def evaluate_cancellation(ctx: ToolContext, order_id: str) -> PolicyDecision:
    """Decide whether cancelling an order is permitted."""
    order_id = order_id.strip().upper()
    pre = _preflight(ctx, order_id)
    if isinstance(pre, PolicyDecision):
        return pre

    status = pre["status"]
    if status in ("cancelled", "refunded"):
        return _deny(
            "order_already_closed", f"Order {order_id} is already {status}; no action is needed."
        )
    if status == "delivered":
        return _deny(
            "already_delivered",
            f"Order {order_id} is delivered and cannot be cancelled. "
            "The customer can request a refund under the refund rules.",
        )
    if status == "shipped":
        return _deny(
            "shipped_not_cancellable",
            f"Order {order_id} has already shipped and cannot be cancelled. "
            "After delivery the customer can request a refund.",
        )
    return _decision(
        Decision.ALLOW,
        "cancellable",
        f"Order {order_id} is {status} and can be cancelled; any captured payment is returned.",
    )
