"""Baseline v1 regression tests for the 4-hop e-commerce trade pipeline."""

from __future__ import annotations

import pytest

from app.db import get_connection, init_db, seed_sku
from app.models import FaultConfig, InsufficientStockError, OrderRequest, ValidationError
from app.pipeline.fulfillment import FulfillmentWorker
from app.pipeline.runner import TradeWatchRunner


def _make_runner(tmp_path):
    db_path = str(tmp_path / "tradewatch_v1.db")
    init_db(db_path)
    seed_sku(db_path, "SKU-BOOK-01", "Distributed Systems Guide", 4900, 10)
    return db_path, TradeWatchRunner(db_path=db_path)


def test_v1_happy_path_four_hop_order(tmp_path):
    db_path, runner = _make_runner(tmp_path)
    req = OrderRequest(
        order_id="ORD-V1-001",
        buyer_id="BUYER-1",
        sku_id="SKU-BOOK-01",
        quantity=2,
    )
    result = runner.process_order(req)
    assert result.status == "FULFILLED"
    assert result.amount_cents == 9800
    assert result.payment_id is not None
    assert result.reservation_id is not None
    assert result.task_id is not None
    assert result.fulfillment_id is not None

    conn = get_connection(db_path)
    try:
        order = conn.execute("SELECT status, amount_cents FROM orders WHERE order_id='ORD-V1-001'").fetchone()
        assert order["status"] == "FULFILLED"
        assert order["amount_cents"] == 9800
        sku = conn.execute("SELECT available_stock, reserved_stock FROM skus WHERE sku_id='SKU-BOOK-01'").fetchone()
        assert sku["available_stock"] == 8
        assert sku["reserved_stock"] == 2
        ful = conn.execute("SELECT status FROM fulfillment_records WHERE order_id='ORD-V1-001'").fetchone()
        assert ful["status"] == "FULFILLED"
    finally:
        conn.close()


def test_v1_payment_callback_idempotency(tmp_path):
    db_path, runner = _make_runner(tmp_path)
    req = OrderRequest(order_id="ORD-V1-002", buyer_id="BUYER-2", sku_id="SKU-BOOK-01", quantity=1)
    order = runner.intake.create_order(req)
    p1 = runner.payment.process_payment(order["order_id"], order["amount_cents"])
    p2 = runner.payment.process_payment(order["order_id"], order["amount_cents"])
    assert p1["payment_id"] == p2["payment_id"]

    conn = get_connection(db_path)
    try:
        cnt = conn.execute("SELECT COUNT(*) FROM payments WHERE order_id='ORD-V1-002'").fetchone()[0]
        assert cnt == 1
    finally:
        conn.close()


def test_v1_insufficient_stock_rejected(tmp_path):
    _, runner = _make_runner(tmp_path)
    req = OrderRequest(order_id="ORD-V1-003", buyer_id="BUYER-3", sku_id="SKU-BOOK-01", quantity=11)
    with pytest.raises(InsufficientStockError):
        runner.process_order(req)


def test_v1_fulfillment_retry_and_dead_letter(tmp_path):
    db_path, runner = _make_runner(tmp_path)
    req_retry = OrderRequest(order_id="ORD-V1-004", buyer_id="BUYER-4", sku_id="SKU-BOOK-01", quantity=1)
    res_retry = runner.process_order(
        req_retry,
        fault=FaultConfig(fulfillment_fail_times=2, fulfillment_error_message="transient outage"),
        max_attempts=3,
    )
    assert res_retry.status == "FULFILLED"

    req_dlq = OrderRequest(order_id="ORD-V1-005", buyer_id="BUYER-5", sku_id="SKU-BOOK-01", quantity=1)
    res_dlq = runner.process_order(
        req_dlq,
        fault=FaultConfig(fulfillment_fail_times=5, fulfillment_error_message="permanent warehouse fault"),
        max_attempts=3,
    )
    assert res_dlq.status == "FULFILLMENT_FAILED"

    conn = get_connection(db_path)
    try:
        q_ok = conn.execute("SELECT status, attempts FROM fulfillment_queue WHERE order_id='ORD-V1-004'").fetchone()
        assert q_ok["status"] == "DONE"
        assert q_ok["attempts"] == 3
        q_dlq = conn.execute("SELECT status, attempts FROM fulfillment_queue WHERE order_id='ORD-V1-005'").fetchone()
        assert q_dlq["status"] == "DEAD_LETTER"
        assert q_dlq["attempts"] == 3
    finally:
        conn.close()

    # Worker returns None when queue is empty
    assert FulfillmentWorker(db_path).process_next() is None


def test_v1_validation_error_rejected(tmp_path):
    _, runner = _make_runner(tmp_path)
    with pytest.raises(ValidationError):
        runner.process_order(OrderRequest(order_id="ORD-V1-006", buyer_id="BUYER-6", sku_id="SKU-BOOK-01", quantity=0))
    with pytest.raises(ValidationError):
        runner.process_order(OrderRequest(order_id="ORD-V1-007", buyer_id="BUYER-7", sku_id="SKU-MISSING", quantity=1))
