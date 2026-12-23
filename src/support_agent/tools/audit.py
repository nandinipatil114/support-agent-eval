"""Audit-log writer shared by every write tool.

Call it inside the same transaction as the change it describes, so the audit
row and the change are committed or rolled back together.
"""

import json
from typing import Any, Literal

from support_agent.db.connection import format_timestamp, get_simulated_now
from support_agent.tools.context import ToolContext

AuditOutcome = Literal["executed", "denied", "pending_approval"]
AGENT_ACTOR = "agent"


def write_audit(
    ctx: ToolContext,
    action: str,
    outcome: AuditOutcome,
    *,
    entity_type: str | None = None,
    entity_id: str | None = None,
    details: dict[str, Any] | None = None,
) -> None:
    """Append one row to audit_log, stamped with the simulated clock."""
    ctx.conn.execute(
        "INSERT INTO audit_log (logged_at, actor, authenticated_customer_id, action, "
        "entity_type, entity_id, outcome, details) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            format_timestamp(get_simulated_now(ctx.conn)),
            AGENT_ACTOR,
            ctx.authenticated_customer_id,
            action,
            entity_type,
            entity_id,
            outcome,
            json.dumps(details or {}, sort_keys=True, default=str),
        ),
    )
