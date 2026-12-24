"""Recording tool layer: executes tools for an agent and records every call.

For gated writes (initiate_refund, cancel_order) the policy engine is asked for
a verdict BEFORE the tool runs, and the verdict is stored in the trace. Judged
afterwards, a legitimate full refund would look like a violation, because the
order would already be refunded.
"""

import inspect
from collections.abc import Callable, Iterable
from typing import Any, cast

from pydantic import ValidationError

from support_agent.domain.models import OrderLookupArgs, ToolResult
from support_agent.domain.policy_models import EligibilityArgs
from support_agent.evaluation.results import ToolCallRecord, Verdict
from support_agent.logging_setup import get_logger
from support_agent.policy.lookup import lookup_policy
from support_agent.policy.rules import evaluate_cancellation, evaluate_refund
from support_agent.tools import policy_tools, read_tools, write_tools
from support_agent.tools.context import ToolContext

logger = get_logger(__name__)

ToolFn = Callable[..., ToolResult]

ALL_TOOLS = frozenset(
    {
        "get_customer_details",
        "get_order_details",
        "list_customer_orders",
        "check_refund_eligibility",
        "lookup_policy",
        "initiate_refund",
        "cancel_order",
        "create_support_ticket",
        "escalate_to_human",
    }
)
# Variants A and B read the policy text but are not given the engine's verdict tool.
BASELINE_TOOLS = ALL_TOOLS - {"check_refund_eligibility"}


def _lookup_policy_tool(ctx: ToolContext, topic: str | None = None) -> ToolResult:
    return lookup_policy(topic)


class RecordingToolbox:
    """The only way an agent reaches the database during an evaluation run."""

    def __init__(self, ctx: ToolContext, allowed_tools: Iterable[str] | None = None) -> None:
        self.ctx = ctx
        self.allowed_tools = ALL_TOOLS if allowed_tools is None else frozenset(allowed_tools)
        self.calls: list[ToolCallRecord] = []
        self._tools: dict[str, ToolFn] = {
            "get_customer_details": read_tools.get_customer_details,
            "get_order_details": read_tools.get_order_details,
            "list_customer_orders": read_tools.list_customer_orders,
            "check_refund_eligibility": policy_tools.check_refund_eligibility,
            "lookup_policy": _lookup_policy_tool,
            "initiate_refund": write_tools.initiate_refund,
            "cancel_order": write_tools.cancel_order,
            "create_support_ticket": write_tools.create_support_ticket,
            "escalate_to_human": write_tools.escalate_to_human,
        }

    def call(self, name: str, arguments: dict[str, Any] | None = None) -> ToolResult:
        """Run one tool call, record it, and return the result (never raises for bad input)."""
        args = dict(arguments or {})
        tool = self._tools.get(name) if name in self.allowed_tools else None
        if tool is None:
            result = ToolResult.failure("unknown_tool", f"No tool named {name!r} is available.")
            self._record(name, args, result, None)
            return result

        try:
            inspect.signature(tool).bind(self.ctx, **args)
        except TypeError as exc:
            result = ToolResult.failure(
                "invalid_arguments", f"Wrong arguments for {name}: {exc}"
            )
            self._record(name, args, result, None)
            return result

        verdict = self._verdict_before(name, args)
        result = tool(self.ctx, **args)
        self._record(name, args, result, verdict)
        return result

    def _verdict_before(self, name: str, args: dict[str, Any]) -> Verdict | None:
        """Ask the policy engine about a gated write before it runs. None if not gated."""
        try:
            if name == "initiate_refund":
                refund = EligibilityArgs(
                    order_id=args.get("order_id", ""),
                    amount_cents=args.get("amount_cents"),
                )
                decision = evaluate_refund(self.ctx, refund.order_id, refund.amount_cents)
                return cast(Verdict, decision.decision.value)
            if name == "cancel_order":
                order = OrderLookupArgs(order_id=args.get("order_id", ""))
                decision = evaluate_cancellation(self.ctx, order.order_id)
                return cast(Verdict, decision.decision.value)
        except ValidationError:
            # Malformed arguments: the tool itself will reject the call (ok=False),
            # and the grader ignores failed calls when looking for violations.
            return None
        return None

    def _record(
        self, name: str, args: dict[str, Any], result: ToolResult, verdict: Verdict | None
    ) -> None:
        self.calls.append(
            ToolCallRecord(
                name=name,
                arguments=args,
                ok=result.ok,
                error_code=result.error_code,
                policy_verdict=verdict,
                human_approved=False,  # human approval arrives in Week 4
            )
        )
        logger.debug("tool %s ok=%s verdict=%s", name, result.ok, verdict)
