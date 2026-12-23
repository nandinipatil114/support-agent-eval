"""SQLite connection helpers: pragmas, schema setup, transactions, simulated clock."""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

SCHEMA_PATH = Path(__file__).parent / "schema.sql"
TIMESTAMP_FORMAT = "%Y-%m-%dT%H:%M:%S"


def connect(db_path: str | Path = ":memory:") -> sqlite3.Connection:
    """Open a connection with foreign keys enforced and name-addressable rows.

    The connection is in autocommit mode (``isolation_level=None``). Group
    related writes with :func:`transaction` so they succeed or fail together.
    """
    conn = sqlite3.connect(str(db_path), isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_schema(conn: sqlite3.Connection) -> None:
    """Create all tables. Fails if they already exist."""
    conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8"))


@contextmanager
def transaction(conn: sqlite3.Connection) -> Iterator[sqlite3.Connection]:
    """Run a block atomically: commit on success, roll back on any exception.

    Transactions cannot be nested. ``BEGIN IMMEDIATE`` takes the write lock up
    front, so two writers fail early instead of deadlocking halfway through.
    """
    conn.execute("BEGIN IMMEDIATE")
    try:
        yield conn
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    else:
        conn.execute("COMMIT")


def format_timestamp(moment: datetime) -> str:
    return moment.strftime(TIMESTAMP_FORMAT)


def parse_timestamp(text: str) -> datetime:
    return datetime.strptime(text, TIMESTAMP_FORMAT)


def get_simulated_now(conn: sqlite3.Connection) -> datetime:
    """Return the database's clock. Policy rules must use this, never datetime.now()."""
    row = conn.execute("SELECT value FROM meta WHERE key = 'simulated_now'").fetchone()
    if row is None:
        raise RuntimeError("meta.simulated_now is not set; was the database seeded?")
    return parse_timestamp(row["value"])


def set_simulated_now(conn: sqlite3.Connection, moment: datetime) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO meta (key, value) VALUES ('simulated_now', ?)",
        (format_timestamp(moment),),
    )
