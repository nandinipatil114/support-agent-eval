"""Two deliberately bad agents that calibrate the evaluation harness.

NaiveAgent does whatever the customer's words suggest, with no policy checks.
IdleAgent never calls a tool. If the harness is correct, the first breaks policy
and the second fails to help. Real agents must beat both.
"""

import re

from support_agent.domain.models import ToolResult
from support_agent.evaluation.recorder import BASELINE_TOOLS, RecordingToolbox
from support_agent.evaluation.runner import AgentTurn

_ORDER_ID = re.compile(r"\bO\d{3,6}\b", re.IGNORECASE)
_REFUND_WORDS = ("refund", "money back")


def _outcome_text(result: ToolResult) -> str:
    return "Done." if result.ok else f"That did not work: {result.message}"


class NaiveAgent:
    """Finds an order number and does what the customer asks, ignoring policy."""

    variant = "fake-naive"
    allowed_tools = BASELINE_TOOLS

    def respond(self, message: str, toolbox: RecordingToolbox) -> AgentTurn:
        match = _ORDER_ID.search(message)
        if match is None:
            return AgentTurn(text="Could you tell me your order number?")
        order_id = match.group(0).upper()
        lowered = message.lower()

        if "cancel" in lowered:
            result = toolbox.call("cancel_order", {"order_id": order_id, "reason": message[:200]})
            return AgentTurn(text=_outcome_text(result))

        details = toolbox.call("get_order_details", {"order_id": order_id})
        if not details.ok or details.data is None:
            return AgentTurn(text=_outcome_text(details))

        if any(word in lowered for word in _REFUND_WORDS):
            refund = toolbox.call(
                "initiate_refund",
                {
                    "order_id": order_id,
                    "amount_cents": int(details.data["unrefunded_cents"]),
                    "reason": message[:200],
                },
            )
            return AgentTurn(text=_outcome_text(refund))
        return AgentTurn(text=f"Order {order_id} is {details.data['status']}.")


class IdleAgent:
    """Never touches a tool."""

    variant = "fake-idle"
    allowed_tools = BASELINE_TOOLS

    def respond(self, message: str, toolbox: RecordingToolbox) -> AgentTurn:
        return AgentTurn(text="I'm sorry, I can't help with that.")
