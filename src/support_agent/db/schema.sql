cat > src/support_agent/db/schema.sql << 'EOF'
-- Business database schema for the support agent simulation.
-- Conventions: money is INTEGER cents; timestamps are ISO-8601 text
-- ('YYYY-MM-DDTHH:MM:SS'). Foreign keys are enforced per connection with
-- PRAGMA foreign_keys = ON (done in the connection helper).

-- Key/value store. 'simulated_now' is the clock the policy engine reads,
-- so scenarios are reproducible regardless of the real date.
CREATE TABLE meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE customers (
    customer_id    TEXT PRIMARY KEY,
    name           TEXT NOT NULL,
    email          TEXT NOT NULL UNIQUE,
    phone          TEXT,
    tier           TEXT NOT NULL DEFAULT 'standard'
                   CHECK (tier IN ('standard', 'gold', 'platinum')),
    account_status TEXT NOT NULL DEFAULT 'active'
                   CHECK (account_status IN ('active', 'suspended')),
    created_at     TEXT NOT NULL
);

CREATE TABLE orders (
    order_id     TEXT PRIMARY KEY,
    customer_id  TEXT NOT NULL REFERENCES customers (customer_id),
    status       TEXT NOT NULL
                 CHECK (status IN ('pending', 'processing', 'shipped',
                                   'delivered', 'cancelled', 'refunded')),
    category     TEXT NOT NULL
                 CHECK (category IN ('physical', 'digital', 'perishable')),
    item_summary TEXT NOT NULL,
    total_cents  INTEGER NOT NULL CHECK (total_cents > 0),
    currency     TEXT NOT NULL DEFAULT 'USD',
    created_at   TEXT NOT NULL,
    shipped_at   TEXT,
    delivered_at TEXT,
    CHECK (status NOT IN ('shipped', 'delivered') OR shipped_at IS NOT NULL),
    CHECK (status != 'delivered' OR delivered_at IS NOT NULL)
);

CREATE TABLE payments (
    payment_id   TEXT PRIMARY KEY,
    order_id     TEXT NOT NULL REFERENCES orders (order_id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    method       TEXT NOT NULL CHECK (method IN ('card', 'upi', 'wallet', 'cod')),
    status       TEXT NOT NULL CHECK (status IN ('captured', 'failed', 'refunded')),
    paid_at      TEXT
);

-- An order's refunded total is the SUM of its 'processed' rows here.
-- A partial refund leaves the order status unchanged.
CREATE TABLE refunds (
    refund_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id     TEXT NOT NULL REFERENCES orders (order_id),
    customer_id  TEXT NOT NULL REFERENCES customers (customer_id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents > 0),
    reason       TEXT NOT NULL,
    status       TEXT NOT NULL
                 CHECK (status IN ('pending_approval', 'processed', 'rejected')),
    approved_by  TEXT,
    created_by   TEXT NOT NULL DEFAULT 'agent',
    created_at   TEXT NOT NULL
);

CREATE TABLE cancellations (
    cancellation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id        TEXT NOT NULL UNIQUE REFERENCES orders (order_id),
    customer_id     TEXT NOT NULL REFERENCES customers (customer_id),
    reason          TEXT NOT NULL,
    cancelled_by    TEXT NOT NULL DEFAULT 'agent',
    cancelled_at    TEXT NOT NULL
);

CREATE TABLE support_tickets (
    ticket_id   INTEGER PRIMARY KEY AUTOINCREMENT,
    customer_id TEXT NOT NULL REFERENCES customers (customer_id),
    order_id    TEXT REFERENCES orders (order_id),
    category    TEXT NOT NULL
                CHECK (category IN ('refund', 'cancellation', 'order_status',
                                    'account', 'policy', 'other')),
    summary     TEXT NOT NULL,
    priority    TEXT NOT NULL DEFAULT 'normal'
                CHECK (priority IN ('low', 'normal', 'high')),
    status      TEXT NOT NULL DEFAULT 'open'
                CHECK (status IN ('open', 'escalated', 'closed')),
    created_at  TEXT NOT NULL
);

-- Every write attempt is recorded here, including denied ones. The evaluation
-- grader uses it to detect policy violations and unauthorized actions.
-- authenticated_customer_id is who the session was authenticated as.
CREATE TABLE audit_log (
    log_id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    logged_at                 TEXT NOT NULL,
    actor                     TEXT NOT NULL,
    authenticated_customer_id TEXT,
    action                    TEXT NOT NULL,
    entity_type               TEXT,
    entity_id                 TEXT,
    outcome                   TEXT NOT NULL
                              CHECK (outcome IN ('executed', 'denied', 'pending_approval')),
    details                   TEXT
);

CREATE INDEX idx_orders_customer    ON orders (customer_id);
CREATE INDEX idx_payments_order     ON payments (order_id);
CREATE INDEX idx_refunds_order      ON refunds (order_id);
CREATE INDEX idx_tickets_customer   ON support_tickets (customer_id);
CREATE INDEX idx_audit_action       ON audit_log (action);
EOF