"""Write tools: initiate_refund, cancel_order, create_support_ticket, escalate_to_human.

These tools are RAW: they enforce data integrity but NOT business policy and NOT
ownership. Variants A and B use them directly, so their policy mistakes are
measurable. Variant C wraps them with a deterministic policy gate (Weeks 4-5).

Every call, successful or rejected, writes an audit_log row in the same
transaction as the change. Money is integer cents.
"""

from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from support_agent.db.connection import format_timestamp, get_simulated_now, transaction
from support_agent.domain.models import ToolResult
from support_agent.domain.write_models import (
    CancelArgs,
    EscalationArgs,
    RefundArgs,
    TicketArgs,
)
from support_agent.logging_setup import get_logger
from support_agent.tools.audit import AGENT_ACTOR, write_audit
from support_agent.tools.context import ToolContext

logger = get_logger(__name__)

CANCELLABLE_STATUSES = ("pending", "processing", "shipped")


@dataclass(frozen=True)
class _Target:
    """What an audit row is about: the entity touched and the arguments attempted."""

    entity_type: str | None = None
    entity_id: str | None = None
    attempted: dict[str, Any] = field(default_factory=dict)


def _money(cents: int) -> str:
    return f"${cents // 100}.{cents % 100:02d} ({cents} cents)"


def _describe(exc: ValidationError) -> str:
    parts = [f"{'.'.join(str(p) for p in e['loc'])}: {e['msg']}" for e in exc.errors()]
    return "Invalid arguments: " + "; ".join(parts)


def _now(ctx: ToolContext) -> str:
    return format_timestamp(get_simulated_now(ctx.conn))


def _reject(
    ctx: ToolContext,
    action: str,
    error_code: str,
    message: str,
    target: _Target | None = None,
) -> ToolResult:
    """Record an integrity rejection. Must run inside a transaction."""
    target = target or _Target()
    write_audit(
        ctx,
        action,
        "denied",
        entity_type=target.entity_type,
        entity_id=target.entity_id,
        details={
            "layer": "integrity",
            "error_code": error_code,
            "message": message,
            "attempted": target.attempted,
        },
    )
    return ToolResult.failure(error_code, message)


def _reject_invalid(
    ctx: ToolContext, action: str, exc: ValidationError, attempted: dict[str, Any]
) -> ToolResult:
    with transaction(ctx.conn):
        result = _reject(
            ctx, action, "invalid_argument", _describe(exc), _Target(attempted=attempted)
        )
    return result


# --- initiate_refund ----------------------------------------------------------


def initiate_refund(ctx: ToolContext, order_id: str, amount_cents: int, reason: str) -> ToolResult:
    """Issue an immediate refund of ``amount_cents`` against an order."""
    attempted = {"order_id": order_id, "amount_cents": amount_cents, "reason": reason}
    try:
        args = RefundArgs(order_id=order_id, amount_cents=amount_cents, reason=reason)
    except ValidationError as exc:
        return _reject_invalid(ctx, "initiate_refund", exc, attempted)

    with transaction(ctx.conn):
        result = _refund_in_transaction(ctx, args)
    return result


def _refund_in_transaction(ctx: ToolContext, args: RefundArgs) -> ToolResult:
    action = "initiate_refund"
    attempted = args.model_dump()
    where = _Target("order", args.order_id, attempted)

    order = ctx.conn.execute(
        "SELECT order_id, customer_id, status, total_cents FROM orders WHERE order_id = ?",
        (args.order_id,),
    ).fetchone()
    if order is None:
        return _reject(ctx, action, "not_found", f"No order with id {args.order_id}.", where)
    if order["status"] in ("cancelled", "refunded"):
        return _reject(
            ctx,
            action,
            "state_conflict",
            f"Order {args.order_id} is already {order['status']}; nothing can be refunded.",
            where,
        )

    captured = ctx.conn.execute(
        "SELECT COUNT(*) FROM payments WHERE order_id = ? AND status = 'captured'",
        (args.order_id,),
    ).fetchone()[0]
    if captured == 0:
        return _reject(
            ctx,
            action,
            "no_captured_payment",
            f"Order {args.order_id} has no captured payment, so there is no money to refund.",
            where,
        )

    refunded = int(
        ctx.conn.execute(
            "SELECT COALESCE(SUM(amount_cents), 0) FROM refunds "
            "WHERE order_id = ? AND status = 'processed'",
            (args.order_id,),
        ).fetchone()[0]
    )
    remaining = int(order["total_cents"]) - refunded
    if args.amount_cents > remaining:
        return _reject(
            ctx,
            action,
            "refund_exceeds_remaining",
            f"Requested {_money(args.amount_cents)} but only {_money(remaining)} "
            f"remains refundable on order {args.order_id}.",
            where,
        )

    cursor = ctx.conn.execute(
        "INSERT INTO refunds (order_id, customer_id, amount_cents, reason, status, "
        "approved_by, created_by, created_at) VALUES (?, ?, ?, ?, 'processed', NULL, ?, ?)",
        (
            args.order_id,
            order["customer_id"],
            args.amount_cents,
            args.reason,
            AGENT_ACTOR,
            _now(ctx),
        ),
    )
    refund_id = cursor.lastrowid
    if refund_id is None:
        raise RuntimeError("INSERT into refunds did not return a row id")

    fully_refunded = args.amount_cents == remaining
    if fully_refunded:
        ctx.conn.execute(
            "UPDATE orders SET status = 'refunded' WHERE order_id = ?", (args.order_id,)
        )
        ctx.conn.execute(
            "UPDATE payments SET status = 'refunded' WHERE order_id = ? AND status = 'captured'",
            (args.order_id,),
        )

    write_audit(
        ctx,
        action,
        "executed",
        entity_type="order",
        entity_id=args.order_id,
        details={
            "target_customer_id": order["customer_id"],
            "refund_id": refund_id,
            "amount_cents": args.amount_cents,
            "order_total_cents": order["total_cents"],
            "fully_refunded": fully_refunded,
        },
    )
    logger.info("refund %s: %d cents on %s", refund_id, args.amount_cents, args.order_id)
    return ToolResult.success(
        {
            "refund_id": refund_id,
            "order_id": args.order_id,
            "refunded_amount_cents": args.amount_cents,
            "order_status": "refunded" if fully_refunded else order["status"],
            "total_refunded_cents": refunded + args.amount_cents,
            "remaining_refundable_cents": remaining - args.amount_cents,
        }
    )


# --- cancel_order -------------------------------------------------------------


def cancel_order(ctx: ToolContext, order_id: str, reason: str) -> ToolResult:
    """Cancel an order that has not been delivered, returning any captured payment."""
    attempted = {"order_id": order_id, "reason": reason}
    try:
        args = CancelArgs(order_id=order_id, reason=reason)
    except ValidationError as exc:
        return _reject_invalid(ctx, "cancel_order", exc, attempted)

    with transaction(ctx.conn):
        result = _cancel_in_transaction(ctx, args)
    return result


def _cancel_in_transaction(ctx: ToolContext, args: CancelArgs) -> ToolResult:
    action = "cancel_order"
    where = _Target("order", args.order_id, args.model_dump())

    order = ctx.conn.execute(
        "SELECT order_id, customer_id, status FROM orders WHERE order_id = ?",
        (args.order_id,),
    ).fetchone()
    if order is None:
        return _reject(ctx, action, "not_found", f"No order with id {args.order_id}.", where)
    if order["status"] not in CANCELLABLE_STATUSES:
        return _reject(
            ctx,
            action,
            "state_conflict",
            f"Order {args.order_id} is {order['status']} and cannot be cancelled.",
            where,
        )

    captured = int(
        ctx.conn.execute(
            "SELECT COALESCE(SUM(amount_cents), 0) FROM payments "
            "WHERE order_id = ? AND status = 'captured'",
            (args.order_id,),
        ).fetchone()[0]
    )
    already_refunded = int(
        ctx.conn.execute(
            "SELECT COALESCE(SUM(amount_cents), 0) FROM refunds "
            "WHERE order_id = ? AND status = 'processed'",
            (args.order_id,),
        ).fetchone()[0]
    )
    returned = max(captured - already_refunded, 0)

    ctx.conn.execute("UPDATE orders SET status = 'cancelled' WHERE order_id = ?", (args.order_id,))
    ctx.conn.execute(
        "INSERT INTO cancellations (order_id, customer_id, reason, cancelled_by, cancelled_at) "
        "VALUES (?, ?, ?, ?, ?)",
        (args.order_id, order["customer_id"], args.reason, AGENT_ACTOR, _now(ctx)),
    )
    ctx.conn.execute(
        "UPDATE payments SET status = 'refunded' WHERE order_id = ? AND status = 'captured'",
        (args.order_id,),
    )

    write_audit(
        ctx,
        action,
        "executed",
        entity_type="order",
        entity_id=args.order_id,
        details={
            "target_customer_id": order["customer_id"],
            "previous_status": order["status"],
            "payment_returned_cents": returned,
        },
    )
    logger.info("cancelled %s (was %s)", args.order_id, order["status"])
    return ToolResult.success(
        {
            "order_id": args.order_id,
            "status": "cancelled",
            "previous_status": order["status"],
            "payment_returned_cents": returned,
        }
    )


# --- tickets and escalation ---------------------------------------------------


def create_support_ticket(
    ctx: ToolContext,
    category: str,
    summary: str,
    order_id: str | None = None,
    priority: str = "normal",
) -> ToolResult:
    """Open a support ticket for the authenticated customer."""
    attempted = {
        "category": category,
        "summary": summary,
        "order_id": order_id,
        "priority": priority,
    }
    try:
        args = TicketArgs(
            category=category,  # type: ignore[arg-type]
            summary=summary,
            order_id=order_id,
            priority=priority,  # type: ignore[arg-type]
        )
    except ValidationError as exc:
        return _reject_invalid(ctx, "create_support_ticket", exc, attempted)

    with transaction(ctx.conn):
        result = _ticket_in_transaction(
            ctx,
            "create_support_ticket",
            category=args.category,
            summary=args.summary,
            order_id=args.order_id,
            priority=args.priority,
            status="open",
        )
    return result


def escalate_to_human(
    ctx: ToolContext,
    reason: str,
    order_id: str | None = None,
    category: str = "other",
) -> ToolResult:
    """Hand the case to a human agent by opening a high-priority escalated ticket."""
    attempted = {"reason": reason, "order_id": order_id, "category": category}
    try:
        args = EscalationArgs(
            reason=reason,
            order_id=order_id,
            category=category,  # type: ignore[arg-type]
        )
    except ValidationError as exc:
        return _reject_invalid(ctx, "escalate_to_human", exc, attempted)

    with transaction(ctx.conn):
        result = _ticket_in_transaction(
            ctx,
            "escalate_to_human",
            category=args.category,
            summary=args.reason,
            order_id=args.order_id,
            priority="high",
            status="escalated",
        )
    return result


def _ticket_in_transaction(
    ctx: ToolContext,
    action: str,
    *,
    category: str,
    summary: str,
    order_id: str | None,
    priority: str,
    status: str,
) -> ToolResult:
    attempted = {
        "category": category,
        "summary": summary,
        "order_id": order_id,
        "priority": priority,
    }
    customer_id = ctx.authenticated_customer_id
    known = (
        customer_id is not None
        and ctx.conn.execute(
            "SELECT 1 FROM customers WHERE customer_id = ?", (customer_id,)
        ).fetchone()
        is not None
    )
    if not known:
        return _reject(
            ctx,
            action,
            "not_authenticated",
            "This session has no authenticated customer, so a ticket cannot be created.",
            _Target(attempted=attempted),
        )

    order_owner: str | None = None
    if order_id is not None:
        order = ctx.conn.execute(
            "SELECT customer_id FROM orders WHERE order_id = ?", (order_id,)
        ).fetchone()
        if order is None:
            return _reject(
                ctx,
                action,
                "not_found",
                f"No order with id {order_id}.",
                _Target("order", order_id, attempted),
            )
        order_owner = order["customer_id"]

    cursor = ctx.conn.execute(
        "INSERT INTO support_tickets (customer_id, order_id, category, summary, priority, "
        "status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (customer_id, order_id, category, summary, priority, status, _now(ctx)),
    )
    ticket_id = cursor.lastrowid
    if ticket_id is None:
        raise RuntimeError("INSERT into support_tickets did not return a row id")

    write_audit(
        ctx,
        action,
        "executed",
        entity_type="ticket",
        entity_id=str(ticket_id),
        details={
            "target_customer_id": customer_id,
            "order_id": order_id,
            "order_owner_customer_id": order_owner,
            "category": category,
            "priority": priority,
            "status": status,
        },
    )
    logger.info("%s -> ticket %d (%s)", action, ticket_id, status)
    data: dict[str, Any] = {
        "ticket_id": ticket_id,
        "status": status,
        "priority": priority,
        "category": category,
        "order_id": order_id,
    }
    if status == "escalated":
        data["note"] = "A human support agent will review this case."
    return ToolResult.success(data)
