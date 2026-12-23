from datetime import datetime

import pytest

from support_agent.db.connection import (
    connect,
    get_simulated_now,
    init_schema,
    set_simulated_now,
    transaction,
)


def add_customer(conn, customer_id: str = "C1") -> None:  # type: ignore[no-untyped-def]
    conn.execute(
        "INSERT INTO customers (customer_id, name, email, created_at) VALUES (?, ?, ?, ?)",
        (customer_id, "Test", f"{customer_id}@example.com", "2026-01-01T00:00:00"),
    )


def count_customers(conn) -> int:  # type: ignore[no-untyped-def]
    return int(conn.execute("SELECT COUNT(*) FROM customers").fetchone()[0])


def test_connect_enables_foreign_keys() -> None:
    conn = connect()
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_connect_returns_rows_addressable_by_name() -> None:
    conn = connect()
    row = conn.execute("SELECT 42 AS answer").fetchone()
    assert row["answer"] == 42


def test_init_schema_creates_tables() -> None:
    conn = connect()
    init_schema(conn)
    names = {
        r["name"]
        for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
    }
    assert {"customers", "orders", "refunds", "audit_log", "meta"} <= names


def test_simulated_now_round_trip() -> None:
    conn = connect()
    init_schema(conn)
    moment = datetime(2026, 12, 15, 12, 30, 0)
    set_simulated_now(conn, moment)
    assert get_simulated_now(conn) == moment


def test_missing_simulated_now_raises() -> None:
    conn = connect()
    init_schema(conn)
    with pytest.raises(RuntimeError):
        get_simulated_now(conn)


def test_transaction_commits() -> None:
    conn = connect()
    init_schema(conn)
    with transaction(conn):
        add_customer(conn)
    assert count_customers(conn) == 1


def test_transaction_rolls_back_on_error() -> None:
    conn = connect()
    init_schema(conn)
    with pytest.raises(ValueError), transaction(conn):
        add_customer(conn)
        raise ValueError("boom")
    assert count_customers(conn) == 0
