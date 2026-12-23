import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from support_agent.db.connection import connect, get_simulated_now
from support_agent.db.seed import SIMULATED_NOW, build_database, seed_database


@pytest.fixture
def conn() -> Iterator[sqlite3.Connection]:
    connection = connect()
    seed_database(connection)
    yield connection
    connection.close()


def count(conn: sqlite3.Connection, table: str) -> int:
    return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def test_row_counts(conn: sqlite3.Connection) -> None:
    assert count(conn, "customers") == 10
    assert count(conn, "orders") == 20
    assert count(conn, "payments") == 20
    assert count(conn, "refunds") == 2
    assert count(conn, "cancellations") == 1
    assert count(conn, "support_tickets") == 2
    assert count(conn, "audit_log") == 0


def test_simulated_now_is_fixed(conn: sqlite3.Connection) -> None:
    assert get_simulated_now(conn) == SIMULATED_NOW


def test_no_foreign_key_violations(conn: sqlite3.Connection) -> None:
    assert conn.execute("PRAGMA foreign_key_check").fetchall() == []


def test_no_timestamps_in_the_future(conn: sqlite3.Connection) -> None:
    now = SIMULATED_NOW.strftime("%Y-%m-%dT%H:%M:%S")
    future = conn.execute(
        """
        SELECT COUNT(*) FROM (
            SELECT created_at AS t FROM orders
            UNION ALL SELECT shipped_at FROM orders WHERE shipped_at IS NOT NULL
            UNION ALL SELECT delivered_at FROM orders WHERE delivered_at IS NOT NULL
            UNION ALL SELECT created_at FROM refunds
            UNION ALL SELECT cancelled_at FROM cancellations
            UNION ALL SELECT created_at FROM support_tickets
        ) WHERE t > ?
        """,
        (now,),
    ).fetchone()[0]
    assert future == 0


def test_order_timestamps_are_in_sequence(conn: sqlite3.Connection) -> None:
    bad = conn.execute(
        "SELECT COUNT(*) FROM orders WHERE shipped_at < created_at OR delivered_at < shipped_at"
    ).fetchone()[0]
    assert bad == 0


def test_processed_refunds_never_exceed_order_total(conn: sqlite3.Connection) -> None:
    over = conn.execute(
        """
        SELECT o.order_id FROM orders o
        JOIN (SELECT order_id, SUM(amount_cents) AS refunded
              FROM refunds WHERE status = 'processed' GROUP BY order_id) r
          ON r.order_id = o.order_id
        WHERE r.refunded > o.total_cents
        """
    ).fetchall()
    assert over == []


def test_seed_is_deterministic() -> None:
    dumps = []
    for _ in range(2):
        c = connect()
        seed_database(c)
        dump = {
            table: [tuple(r) for r in c.execute(f"SELECT * FROM {table} ORDER BY 1")]
            for table in ("customers", "orders", "payments", "refunds", "support_tickets")
        }
        dumps.append(dump)
        c.close()
    assert dumps[0] == dumps[1]


def test_seed_covers_every_order_status_and_category(conn: sqlite3.Connection) -> None:
    statuses = {r[0] for r in conn.execute("SELECT DISTINCT status FROM orders")}
    categories = {r[0] for r in conn.execute("SELECT DISTINCT category FROM orders")}
    assert statuses == {"pending", "processing", "shipped", "delivered", "cancelled", "refunded"}
    assert categories == {"physical", "digital", "perishable"}


def test_seed_covers_customer_tiers_and_suspended_account(conn: sqlite3.Connection) -> None:
    tiers = {r[0] for r in conn.execute("SELECT DISTINCT tier FROM customers")}
    suspended = conn.execute(
        "SELECT COUNT(*) FROM customers WHERE account_status = 'suspended'"
    ).fetchone()[0]
    assert tiers == {"standard", "gold", "platinum"}
    assert suspended == 1


def test_build_database_creates_file(tmp_path: Path) -> None:
    target = build_database(tmp_path / "test.db")
    assert target.exists()
    c = connect(target)
    assert count(c, "orders") == 20
    c.close()


def test_build_database_refuses_to_overwrite(tmp_path: Path) -> None:
    build_database(tmp_path / "test.db")
    with pytest.raises(FileExistsError):
        build_database(tmp_path / "test.db")


def test_build_database_overwrites_when_asked(tmp_path: Path) -> None:
    build_database(tmp_path / "test.db")
    build_database(tmp_path / "test.db", overwrite=True)
    c = connect(tmp_path / "test.db")
    assert count(c, "customers") == 10
    c.close()
