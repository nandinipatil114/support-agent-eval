"""Policy-aware tools. check_refund_eligibility only reads; it never changes anything."""

from pydantic import ValidationError

from support_agent.domain.models import ToolResult
from support_agent.domain.policy_models import EligibilityArgs
from support_agent.policy.rules import evaluate_refund
from support_agent.tools.context import ToolContext


def check_refund_eligibility(
    ctx: ToolContext, order_id: str, amount_cents: int | None = None
) -> ToolResult:
    """Ask the policy engine whether a refund would be allowed, without making it.

    A DENY verdict is still a successful tool call (ok=True): the decision is the data.
    ``ok=False`` is reserved for malformed arguments.
    """
    try:
        args = EligibilityArgs(order_id=order_id, amount_cents=amount_cents)
    except ValidationError:
        return ToolResult.failure(
            "invalid_argument",
            "order_id must be a letter followed by 3 to 6 digits (for example O1001), "
            "and amount_cents, if given, must be a positive whole number of cents.",
        )
    return ToolResult.success(evaluate_refund(ctx, args.order_id, args.amount_cents))
