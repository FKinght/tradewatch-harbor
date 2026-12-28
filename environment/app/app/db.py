"""SQLite WAL database initialization and connection helpers for TradeWatch."""

from __future__ import annotations

import sqlite3
from pathlib import Path

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS skus (
    sku_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    unit_price_cents INTEGER NOT NULL CHECK (unit_price_cents >= 0),
    initial_stock INTEGER NOT NULL CHECK (initial_stock >= 0),
    available_stock INTEGER NOT NULL,
    reserved_stock INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    buyer_id TEXT NOT NULL,
    sku_id TEXT NOT NULL REFERENCES skus(sku_id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
    status TEXT NOT NULL,
    buyer_phone TEXT NOT NULL DEFAULT '',
    buyer_email TEXT NOT NULL DEFAULT '',
    buyer_address TEXT NOT NULL DEFAULT '',
    buyer_id_card TEXT NOT NULL DEFAULT '',
    payment_card_no TEXT NOT NULL DEFAULT '',
    trace_id TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS payments (
    payment_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL UNIQUE REFERENCES orders(order_id),
    amount_cents INTEGER NOT NULL CHECK (amount_cents >= 0),
    status TEXT NOT NULL,
    provider_ref TEXT NOT NULL,
    card_no TEXT NOT NULL DEFAULT '',
    latency_ms REAL NOT NULL DEFAULT 0.0,
    trace_id TEXT,
    paid_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS inventory_reservations (
    reservation_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL UNIQUE REFERENCES orders(order_id),
    sku_id TEXT NOT NULL REFERENCES skus(sku_id),
    quantity INTEGER NOT NULL CHECK (quantity > 0),
    status TEXT NOT NULL,
    trace_id TEXT,
    created_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS fulfillment_queue (
    task_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL REFERENCES orders(order_id),
    payload_json TEXT NOT NULL,
    status TEXT NOT NULL,
    attempts INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    last_error TEXT,
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS fulfillment_records (
    fulfillment_id TEXT PRIMARY KEY,
    order_id TEXT NOT NULL UNIQUE REFERENCES orders(order_id),
    task_id TEXT NOT NULL REFERENCES fulfillment_queue(task_id),
    warehouse_code TEXT NOT NULL,
    tracking_no TEXT NOT NULL,
    status TEXT NOT NULL,
    trace_id TEXT,
    fulfilled_at REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS spans (
    span_id TEXT PRIMARY KEY,
    trace_id TEXT NOT NULL,
    parent_span_id TEXT,
    order_id TEXT,
    stage TEXT NOT NULL,
    name TEXT NOT NULL,
    status TEXT NOT NULL,
    start_time REAL NOT NULL,
    end_time REAL NOT NULL,
    duration_ms REAL NOT NULL,
    attributes_json TEXT NOT NULL DEFAULT '{}',
    error_type TEXT,
    error_message TEXT
);

CREATE INDEX IF NOT EXISTS idx_spans_trace_id ON spans(trace_id);
CREATE INDEX IF NOT EXISTS idx_spans_stage_time ON spans(stage, start_time);
CREATE INDEX IF NOT EXISTS idx_spans_order_id ON spans(order_id);

CREATE TABLE IF NOT EXISTS alert_events (
    alert_id TEXT PRIMARY KEY,
    alert_name TEXT NOT NULL,
    severity TEXT NOT NULL,
    observed_value REAL NOT NULL,
    threshold REAL NOT NULL,
    window_start REAL NOT NULL,
    window_end REAL NOT NULL,
    sample_trace_ids_json TEXT NOT NULL DEFAULT '[]',
    sample_order_ids_json TEXT NOT NULL DEFAULT '[]',
    summary TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL
);
"""


def get_connection(db_path: str) -> sqlite3.Connection:
    """Open a SQLite connection configured for WAL concurrency and FK enforcement."""
    conn = sqlite3.connect(db_path, timeout=10.0, isolation_level="DEFERRED")
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    conn.execute("PRAGMA busy_timeout=5000;")
    return conn


def init_db(db_path: str) -> None:
    """Initialize the database file and create canonical TradeWatch tables."""
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    conn = get_connection(db_path)
    try:
        conn.executescript(SCHEMA_SQL)
        conn.commit()
    finally:
        conn.close()


def seed_sku(
    db_path: str,
    sku_id: str,
    name: str,
    unit_price_cents: int,
    initial_stock: int,
) -> None:
    """Insert or reset a SKU row for testing and pipeline runs."""
    conn = get_connection(db_path)
    try:
        with conn:
            conn.execute(
                """
                INSERT INTO skus (sku_id, name, unit_price_cents, initial_stock, available_stock, reserved_stock)
                VALUES (?, ?, ?, ?, ?, 0)
                ON CONFLICT(sku_id) DO UPDATE SET
                    name=excluded.name,
                    unit_price_cents=excluded.unit_price_cents,
                    initial_stock=excluded.initial_stock,
                    available_stock=excluded.available_stock,
                    reserved_stock=0
                """,
                (sku_id, name, int(unit_price_cents), int(initial_stock), int(initial_stock)),
            )
    finally:
        conn.close()
