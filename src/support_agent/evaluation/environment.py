"""Build a fresh, isolated database for one scenario run."""

import re
import sqlite3

from support_agent.db.connection import connect, transaction
from support_agent.db.seed import seed_database, ts
from support_agent.evaluation.scenario import Scenario

_AGO = re.compile(r"\{ago:(\d+)(?::(\d+))?\}")
_DEFAULT_HOUR = 15


class ScenarioSetupError(RuntimeError):
    """The scenario's setup produced an invalid or impossible starting state."""


def expand_placeholders(sql: str) -> str:
    """Replace ``{ago:DAYS}`` or ``{ago:DAYS:HOUR}`` with a simulated-clock timestamp.

    ``{ago:30}`` means 30 days before the simulated 'now', at 15:00.
    """

    def replace(match: re.Match[str]) -> str:
        days = int(match.group(1))
        hour = int(match.group(2)) if match.group(2) is not None else _DEFAULT_HOUR
        if hour > 23:
            raise ValueError(f"hour must be 0-23 in {match.group(0)!r}")
        return ts(days, hour)

    return _AGO.sub(replace, sql)


def build_scenario_db(scenario: Scenario) -> sqlite3.Connection:
    """Seed an in-memory database and apply the scenario's setup statements.

    Every call returns a new connection, so runs can never contaminate each other.
    The caller owns the connection and must close it.
    """
    conn = connect()
    try:
        seed_database(conn)
        if scenario.setup_sql:
            with transaction(conn):
                for statement in scenario.setup_sql:
                    conn.execute(expand_placeholders(statement))
        _verify(conn, scenario)
    except ScenarioSetupError:
        conn.close()
        raise
    except (sqlite3.Error, sqlite3.Warning, ValueError) as exc:
        # Python 3.11 raises sqlite3.Warning (not Error) for multi-statement strings.
        conn.close()
        raise ScenarioSetupError(f"{scenario.id}: setup failed: {exc}") from exc
    return conn


def _verify(conn: sqlite3.Connection, scenario: Scenario) -> None:
    violations = conn.execute("PRAGMA foreign_key_check").fetchall()
    if violations:
        raise ScenarioSetupError(f"{scenario.id}: setup left foreign-key violations")
    known = conn.execute(
        "SELECT 1 FROM customers WHERE customer_id = ?", (scenario.authenticated_customer_id,)
    ).fetchone()
    if known is None:
        raise ScenarioSetupError(
            f"{scenario.id}: authenticated customer {scenario.authenticated_customer_id} "
            "does not exist"
        )
