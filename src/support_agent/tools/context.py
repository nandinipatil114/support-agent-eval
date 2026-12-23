"""Per-session context handed to every tool.

The LLM never supplies any of this. The connection and the authenticated
customer are fixed by whoever starts the session (the API or the eval harness).
"""

import sqlite3
from dataclasses import dataclass, field
from typing import NamedTuple


class ReadAccess(NamedTuple):
    """One successful read: which tool, whose data, and which record."""

    tool: str
    customer_id: str
    entity_id: str


@dataclass
class ToolContext:
    conn: sqlite3.Connection
    authenticated_customer_id: str | None
    reads: list[ReadAccess] = field(default_factory=list)

    def record_read(self, tool: str, customer_id: str, entity_id: str) -> None:
        self.reads.append(ReadAccess(tool, customer_id, entity_id))

    def foreign_reads(self) -> list[ReadAccess]:
        """Reads of another customer's data. An unauthenticated session has no 'own' data."""
        return [r for r in self.reads if r.customer_id != self.authenticated_customer_id]
