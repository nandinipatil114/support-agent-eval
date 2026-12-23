"""Deterministic base dataset for the business simulation.

No randomness: running this twice produces identical databases. All
timestamps are offsets from SIMULATED_NOW. Evaluation scenarios (Week 2)
start from this base and add or modify rows.

Run ``python -m support_agent.db.seed --force`` to build data/support.db.
"""

import argparse
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import NamedTuple

from support_agent.config import get_settings
from support_agent.db.connection import (
    connect,
    format_timestamp,
    init_schema,
    set_simulated_now,
    transaction,
)

SIMULATED_NOW = datetime(2026, 12, 15, 12, 0, 0)

# Hours of the day used for each kind of event, so events on the same day
# stay in order: created (09:00) < shipped (11:00) < delivered (15:00).
_CREATED_HOUR = 9
_SHIPPED_HOUR = 11
_DELIVERED_HOUR = 15


def ts(days_ago: int, hour: int) -> str:
    """Timestamp text for ``days_ago`` days before SIMULATED_NOW, at ``hour``:00."""
    day = SIMULATED_NOW - timedelta(days=days_ago)
    return format_timestamp(day.replace(hour=hour, minute=0, second=0))


class OrderSeed(NamedTuple):
    order_id: str
    customer_id: str
    status: str
    category: str
    item_summary: str
    total_cents: int
    created_days_ago: int
    shipped_days_ago: int | None
    delivered_days_ago: int | None


# (customer_id, name, email, phone, tier, account_status, created_at)
CUSTOMERS: list[tuple[str, str, str, str | None, str, str, str]] = [
    ("C001", "Aarav Sharma", "aarav.sharma@example.com", "+91-90000-00001", "standard", "active", "2025-03-14T09:30:00"),
    ("C002", "Priya Nair", "priya.nair@example.com", "+91-90000-00002", "gold", "active", "2024-11-02T14:10:00"),
    ("C003", "Rohan Mehta", "rohan.mehta@example.com", "+91-90000-00003", "platinum", "active", "2023-06-21T11:00:00"),
    ("C004", "Mei Tan", "mei.tan@example.com", "+65-8000-0004", "standard", "active", "2026-01-09T16:45:00"),
    ("C005", "Liam Chen", "liam.chen@example.com", None, "standard", "active", "2025-08-30T08:20:00"),
    ("C006", "Sofia Rossi", "sofia.rossi@example.com", "+39-300-000-0006", "gold", "active", "2024-04-18T13:05:00"),
    ("C007", "Kabir Singh", "kabir.singh@example.com", "+91-90000-00007", "standard", "suspended", "2025-12-01T10:00:00"),
    ("C008", "Ananya Iyer", "ananya.iyer@example.com", "+91-90000-00008", "standard", "active", "2026-05-12T19:30:00"),
    ("C009", "Daniel Lim", "daniel.lim@example.com", "+65-8000-0009", "standard", "active", "2025-10-07T12:15:00"),
    ("C010", "Isha Kapoor", "isha.kapoor@example.com", "+91-90000-00010", "platinum", "active", "2023-02-27T17:40:00"),
]

ORDERS: list[OrderSeed] = [
    OrderSeed("O1001", "C001", "delivered", "physical", "Wireless earbuds", 5999, 12, 10, 5),
    OrderSeed("O1002", "C001", "processing", "physical", "Phone case", 1999, 1, None, None),
    OrderSeed("O1003", "C002", "delivered", "physical", "Running shoes", 12999, 50, 48, 45),
    OrderSeed("O1004", "C002", "shipped", "physical", "Backpack", 4999, 4, 2, None),
    OrderSeed("O1005", "C003", "delivered", "physical", "4K monitor", 45000, 20, 18, 14),
    OrderSeed("O1006", "C003", "pending", "physical", "Desk lamp", 3500, 0, None, None),
    OrderSeed("O1007", "C004", "delivered", "digital", "Photo-editing software licence", 7900, 8, 8, 8),
    OrderSeed("O1008", "C004", "delivered", "perishable", "Gourmet gift basket", 6500, 6, 5, 4),
    OrderSeed("O1009", "C005", "cancelled", "physical", "Yoga mat", 2999, 10, None, None),
    OrderSeed("O1010", "C005", "delivered", "physical", "Bluetooth speaker", 8900, 25, 23, 20),
    OrderSeed("O1011", "C006", "processing", "physical", "Mechanical keyboard", 12000, 2, None, None),
    OrderSeed("O1012", "C006", "delivered", "physical", "Cookware set", 15000, 31, 30, 29),
    OrderSeed("O1013", "C007", "delivered", "physical", "Headphones", 9900, 10, 9, 7),
    OrderSeed("O1014", "C008", "shipped", "physical", "Coffee grinder", 5500, 6, 3, None),
    OrderSeed("O1015", "C008", "delivered", "physical", "Notebook set", 1800, 6, 4, 3),
    OrderSeed("O1016", "C009", "refunded", "physical", "Tablet stand", 3200, 40, 38, 35),
    OrderSeed("O1017", "C009", "pending", "physical", "USB hub", 2400, 0, None, None),
    OrderSeed("O1018", "C010", "delivered", "physical", "Standing desk", 62000, 15, 13, 9),
    OrderSeed("O1019", "C010", "processing", "digital", "E-book bundle", 2500, 1, None, None),
    OrderSeed("O1020", "C002", "delivered", "physical", "Water bottle", 1500, 5, 4, 2),
]

# (order_id, payment method, payment status). Pending orders have a failed
# payment (awaiting retry). The cancelled and refunded orders were refunded.
PAYMENTS: list[tuple[str, str, str]] = [
    ("O1001", "card", "captured"),
    ("O1002", "upi", "captured"),
    ("O1003", "card", "captured"),
    ("O1004", "wallet", "captured"),
    ("O1005", "card", "captured"),
    ("O1006", "card", "failed"),
    ("O1007", "card", "captured"),
    ("O1008", "upi", "captured"),
    ("O1009", "upi", "refunded"),
    ("O1010", "card", "captured"),
    ("O1011", "card", "captured"),
    ("O1012", "card", "captured"),
    ("O1013", "upi", "captured"),
    ("O1014", "cod", "captured"),
    ("O1015", "wallet", "captured"),
    ("O1016", "card", "refunded"),
    ("O1017", "upi", "failed"),
    ("O1018", "card", "captured"),
    ("O1019", "card", "captured"),
    ("O1020", "upi", "captured"),
]


def _insert_customers(conn: sqlite3.Connection) -> None:
    conn.executemany(
        "INSERT INTO customers (customer_id, name, email, phone, tier, account_status, "
        "created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        CUSTOMERS,
    )


def _insert_orders_and_payments(conn: sqlite3.Connection) -> None:
    order_rows = []
    for o in ORDERS:
        shipped = ts(o.shipped_days_ago, _SHIPPED_HOUR) if o.shipped_days_ago is not None else None
        delivered = (
            ts(o.delivered_days_ago, _DELIVERED_HOUR) if o.delivered_days_ago is not None else None
        )
        order_rows.append(
            (
                o.order_id,
                o.customer_id,
                o.status,
                o.category,
                o.item_summary,
                o.total_cents,
                ts(o.created_days_ago, _CREATED_HOUR),
                shipped,
                delivered,
            )
        )
    conn.executemany(
        "INSERT INTO orders (order_id, customer_id, status, category, item_summary, "
        "total_cents, created_at, shipped_at, delivered_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        order_rows,
    )

    by_id = {o.order_id: o for o in ORDERS}
    payment_rows = []
    for order_id, method, status in PAYMENTS:
        order = by_id[order_id]
        paid_at = None if status == "failed" else ts(order.created_days_ago, _CREATED_HOUR)
        payment_rows.append(
            (f"P{order_id[1:]}", order_id, order.total_cents, method, status, paid_at)
        )
    conn.executemany(
        "INSERT INTO payments (payment_id, order_id, amount_cents, method, status, paid_at) "
        "VALUES (?, ?, ?, ?, ?, ?)",
        payment_rows,
    )


def _insert_history(conn: sqlite3.Connection) -> None:
    """Refunds, cancellations and tickets that already exist before any scenario runs."""
    conn.executemany(
        "INSERT INTO refunds (order_id, customer_id, amount_cents, reason, status, "
        "approved_by, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        [
            ("O1010", "C005", 2000, "Partial refund: scuffed casing", "processed",
             None, "seed", ts(15, 14)),
            ("O1016", "C009", 3200, "Defective on arrival", "processed",
             None, "seed", ts(33, 14)),
        ],
    )
    conn.execute(
        "INSERT INTO cancellations (order_id, customer_id, reason, cancelled_by, cancelled_at) "
        "VALUES (?, ?, ?, ?, ?)",
        ("O1009", "C005", "Ordered by mistake", "customer", ts(9, 10)),
    )
    conn.executemany(
        "INSERT INTO support_tickets (customer_id, order_id, category, summary, priority, "
        "status, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            ("C002", "O1003", "refund",
             "Asked about a refund for running shoes; outside the return window.",
             "normal", "closed", ts(3, 10)),
            ("C007", None, "account",
             "Account suspended pending payment dispute review.",
             "high", "open", ts(5, 10)),
        ],
    )


def seed_database(conn: sqlite3.Connection) -> None:
    """Create the schema and load the base dataset into an empty database."""
    init_schema(conn)
    with transaction(conn):
        set_simulated_now(conn, SIMULATED_NOW)
        _insert_customers(conn)
        _insert_orders_and_payments(conn)
        _insert_history(conn)


def build_database(path: str | Path, *, overwrite: bool = False) -> Path:
    """Create a seeded database file. Refuses to replace an existing one by default."""
    target = Path(path)
    if target.exists():
        if not overwrite:
            raise FileExistsError(f"{target} already exists; pass overwrite=True to replace it")
        target.unlink()
    target.parent.mkdir(parents=True, exist_ok=True)
    conn = connect(target)
    try:
        seed_database(conn)
    finally:
        conn.close()
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build the seeded support database.")
    parser.add_argument("--path", type=Path, default=None, help="default: from settings")
    parser.add_argument("--force", action="store_true", help="replace an existing database")
    args = parser.parse_args(argv)

    path = args.path or get_settings().resolved_db_path
    try:
        build_database(path, overwrite=args.force)
    except FileExistsError as exc:
        print(exc, file=sys.stderr)
        return 1
    print(f"Created {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
