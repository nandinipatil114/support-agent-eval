import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

import support_agent

SCHEMA_PATH = Path(support_agent.__file__).parent / "db" / "schema.sql"

EXPECTED_TABLES = {
    "meta",
    "customers",
    "orders",
    "payments",
    "refunds",
    "cancellations",
    "support_tickets",
    "audit_log",
}


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = sqlite3.connect(":memory:")
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript(SCHEMA_PATH.read_text())
    yield connection
    connection.close()


def insert_customer(
    conn: sqlite3.Connection, customer_id: str = "C1", email: str = "a@example.com"
) -> None:
    conn.execute(
        "INSERT INTO customers (customer_id, name, email, created_at) VALUES (?, ?, ?, ?)",
        (customer_id, "Test User", email, "2026-01-01T00:00:00"),
    )


def insert_order(conn: sqlite3.Connection, **overrides: object) -> None:
    row: dict[str, object] = {
        "order_id": "O1",
        "customer_id": "C1",
        "status": "processing",
        "category": "physical",
        "item_summary": "Test item",
        "total_cents": 5000,
        "created_at": "2026-12-01T10:00:00",
        "shipped_at": None,
        "delivered_at": None,
    }
    row.update(overrides)
    conn.execute(
        "INSERT INTO orders (order_id, customer_id, status, category, item_summary, "
        "total_cents, created_at, shipped_at, delivered_at) "
        "VALUES (:order_id, :customer_id, :status, :category, :item_summary, "
        ":total_cents, :created_at, :shipped_at, :delivered_at)",
        row,
    )


def test_all_expected_tables_exist(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
    ).fetchall()
    assert {r[0] for r in rows} == EXPECTED_TABLES


def test_valid_order_is_accepted(conn: sqlite3.Connection) -> None:
    insert_customer(conn)
    insert_order(conn)
    count = conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    assert count == 1


def test_foreign_key_is_enforced(conn: sqlite3.Connection) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        insert_order(conn, customer_id="NO_SUCH_CUSTOMER")


def test_non_positive_total_is_rejected(conn: sqlite3.Connection) -> None:
    insert_customer(conn)
    with pytest.raises(sqlite3.IntegrityError):
        insert_order(conn, total_cents=0)


def test_delivered_order_requires_delivery_timestamp(conn: sqlite3.Connection) -> None:
    insert_customer(conn)
    with pytest.raises(sqlite3.IntegrityError):
        insert_order(conn, status="delivered", shipped_at="2026-12-02T09:00:00")


def test_shipped_order_requires_ship_timestamp(conn: sqlite3.Connection) -> None:
    insert_customer(conn)
    with pytest.raises(sqlite3.IntegrityError):
        insert_order(conn, status="shipped")


def test_duplicate_email_is_rejected(conn: sqlite3.Connection) -> None:
    insert_customer(conn, "C1", "same@example.com")
    with pytest.raises(sqlite3.IntegrityError):
        insert_customer(conn, "C2", "same@example.com")


def test_refund_amount_must_be_positive(conn: sqlite3.Connection) -> None:
    insert_customer(conn)
    insert_order(conn)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO refunds (order_id, customer_id, amount_cents, reason, status, "
            "created_at) VALUES ('O1', 'C1', 0, 'test', 'processed', '2026-12-02T00:00:00')"
        )
