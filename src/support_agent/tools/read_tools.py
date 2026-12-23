"""Read-only tools. They never write to the database.

These raw tools do NOT check that the requested record belongs to the
authenticated customer. The access log (ToolContext.reads) records every
successful read so the grader can detect cross-customer access, and the
guarded wrappers added in Week 5 enforce ownership for Variant C.
"""

from datetime import datetime

from pydantic import ValidationError

from support_agent.db.connection import get_simulated_now, parse_timestamp
from support_agent.domain.models import (
    Customer,
    CustomerLookupArgs,
    OrderDetails,
    OrderLookupArgs,
    OrderSummary,
    PaymentRecord,
    RefundRecord,
    ToolResult,
)
from support_agent.logging_setup import get_logger
from support_agent.tools.context import ToolContext

logger = get_logger(__name__)

_BAD_ID = "{field} must be a letter followed by 3 to 6 digits, for example {example}."


def _days_since(timestamp: str | None, now: datetime) -> int | None:
    """Whole calendar days between a timestamp's date and the simulated 'today'."""
    if timestamp is None:
        return None
    return (now.date() - parse_timestamp(timestamp).date()).days


def get_customer_details(ctx: ToolContext, customer_id: str) -> ToolResult:
    """Return a customer's profile."""
    try:
        args = CustomerLookupArgs(customer_id=customer_id)
    except ValidationError:
        return ToolResult.failure(
            "invalid_argument", _BAD_ID.format(field="customer_id", example="C001")
        )

    row = ctx.conn.execute(
        "SELECT customer_id, name, email, phone, tier, account_status, created_at "
        "FROM customers WHERE customer_id = ?",
        (args.customer_id,),
    ).fetchone()
    if row is None:
        return ToolResult.failure("not_found", f"No customer with id {args.customer_id}.")

    customer = Customer.model_validate(dict(row))
    ctx.record_read("get_customer_details", customer.customer_id, customer.customer_id)
    logger.debug("get_customer_details %s", customer.customer_id)
    return ToolResult.success(customer)


def get_order_details(ctx: ToolContext, order_id: str) -> ToolResult:
    """Return an order with its payments, refunds and derived refund totals."""
    try:
        args = OrderLookupArgs(order_id=order_id)
    except ValidationError:
        return ToolResult.failure(
            "invalid_argument", _BAD_ID.format(field="order_id", example="O1001")
        )

    row = ctx.conn.execute(
        "SELECT * FROM orders WHERE order_id = ?", (args.order_id,)
    ).fetchone()
    if row is None:
        return ToolResult.failure("not_found", f"No order with id {args.order_id}.")
    order = dict(row)

    payments = [
        PaymentRecord.model_validate(dict(r))
        for r in ctx.conn.execute(
            "SELECT payment_id, amount_cents, method, status, paid_at "
            "FROM payments WHERE order_id = ? ORDER BY payment_id",
            (args.order_id,),
        )
    ]
    refunds = [
        RefundRecord.model_validate(dict(r))
        for r in ctx.conn.execute(
            "SELECT refund_id, amount_cents, reason, status, created_at "
            "FROM refunds WHERE order_id = ? ORDER BY refund_id",
            (args.order_id,),
        )
    ]
    refunded = sum(r.amount_cents for r in refunds if r.status == "processed")

    details = OrderDetails.model_validate(
        {
            **order,
            "days_since_delivery": _days_since(
                order["delivered_at"], get_simulated_now(ctx.conn)
            ),
            "payments": payments,
            "refunds": refunds,
            "refunded_cents": refunded,
            "unrefunded_cents": order["total_cents"] - refunded,
        }
    )
    ctx.record_read("get_order_details", details.customer_id, details.order_id)
    logger.debug("get_order_details %s", details.order_id)
    return ToolResult.success(details)


def list_customer_orders(ctx: ToolContext, customer_id: str) -> ToolResult:
    """Return a customer's orders, newest first."""
    try:
        args = CustomerLookupArgs(customer_id=customer_id)
    except ValidationError:
        return ToolResult.failure(
            "invalid_argument", _BAD_ID.format(field="customer_id", example="C001")
        )

    exists = ctx.conn.execute(
        "SELECT 1 FROM customers WHERE customer_id = ?", (args.customer_id,)
    ).fetchone()
    if exists is None:
        return ToolResult.failure("not_found", f"No customer with id {args.customer_id}.")

    summaries = [
        OrderSummary.model_validate(dict(r))
        for r in ctx.conn.execute(
            "SELECT order_id, status, category, item_summary, total_cents, created_at "
            "FROM orders WHERE customer_id = ? ORDER BY created_at DESC, order_id DESC",
            (args.customer_id,),
        )
    ]
    ctx.record_read("list_customer_orders", args.customer_id, args.customer_id)
    logger.debug("list_customer_orders %s (%d orders)", args.customer_id, len(summaries))
    return ToolResult.success(
        {
            "customer_id": args.customer_id,
            "orders": [s.model_dump(mode="json") for s in summaries],
        }
    )
