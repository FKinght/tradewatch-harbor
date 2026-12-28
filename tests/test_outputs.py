"""Independent TradeWatch Harbor verifier suite (M1-M4)."""

from __future__ import annotations

import hashlib
import json
import re
import threading
import urllib.request
from collections import defaultdict
from pathlib import Path

import pytest

from app.db import get_connection, init_db, seed_sku
from app.models import (
    FaultConfig,
    FulfillmentError,
    InsufficientStockError,
    OrderRequest,
    PaymentError,
    SLOConfig,
    ValidationError,
)
from app.pipeline.fulfillment import FulfillmentWorker
from app.pipeline.runner import TradeWatchRunner
from app.telemetry.redacted_log import StructuredLogger, redact_payload, redact_text
from app.telemetry.trace_ctx import (
    TraceManager,
    format_traceparent,
    get_current_context,
    get_trace_tree,
    parse_traceparent,
)

# Synthetic placeholder PII samples (documented in RIGHTS_AND_PROVENANCE.md)
SYN_PHONE_PLAIN = "13800000001"
SYN_PHONE_INTL_DASH = "+86 139-0000-1234"
SYN_PHONE_INTL_COMPACT = "+86-18600005678"
SYN_PHONE_SPACED = "137 0000 4321"
SYN_CARD_19 = "6222020000000000001"
SYN_CARD_16_DASH = "4111-1111-1111-1111"
SYN_CARD_16_SPACE = "5500 0000 0000 0004"
SYN_ID_UPPER = "11010119900101001X"
SYN_ID_LOWER = "31010119920202002x"
SYN_EMAIL = "buyer001@example.invalid"
SYN_CN_ADDR = "北京市海淀区测试路 88 号 1 号楼 101 室"
SYN_EN_ADDR = "123 Demo Test Street Apt 4B"
SYN_SECRET = "SUPER_SECRET_TOKEN_XYZ999"

_HEX32_RE = re.compile(r"^[0-9a-f]{32}$")
_HEX16_RE = re.compile(r"^[0-9a-f]{16}$")
_ISO_Z_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(\.\d+)?Z$")
_PROM_LINE_RE = re.compile(r"^([a-zA-Z_:][a-zA-Z0-9_:]*)(?:\{([^}]*)\})?\s+([+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?)$")
_PROM_LABEL_RE = re.compile(r'([a-zA-Z_][a-zA-Z0-9_]*)\s*=\s*"((?:\\.|[^"\\])*)"')


class _FakeClock:
    def __init__(self, start: float = 1_735_000_000.0) -> None:
        self.t = float(start)

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += float(seconds)


def _parse_prometheus(text: str) -> tuple[dict[str, str], dict[str, list[tuple[dict[str, str], float]]]]:
    types: dict[str, str] = {}
    samples: dict[str, list[tuple[dict[str, str], float]]] = defaultdict(list)
    for raw in text.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("# TYPE "):
            parts = line.split()
            if len(parts) >= 4:
                types[parts[2]] = parts[3]
            continue
        if line.startswith("#"):
            continue
        m = _PROM_LINE_RE.match(line)
        assert m, f"Invalid Prometheus metric line: {line!r}"
        name, label_str, val_str = m.group(1), m.group(2) or "", m.group(3)
        labels: dict[str, str] = {}
        if label_str:
            for lm in _PROM_LABEL_RE.finditer(label_str):
                key = lm.group(1)
                assert key not in labels, f"Duplicate label name: {key} in {name}"
                labels[key] = lm.group(2).replace('\\"', '"').replace("\\n", "\n").replace("\\\\", "\\")
        samples[name].append((labels, float(val_str)))
    return types, samples


def _make_env(tmp_path, clock=None, slo_config=None, stock=200):
    db_path = str(tmp_path / "tradewatch.db")
    log_path = str(tmp_path / "tradewatch.log")
    init_db(db_path)
    seed_sku(db_path, "SKU-A", "Mechanical Keyboard", 12500, stock)
    seed_sku(db_path, "SKU-B", "USB-C Dock", 8900, stock)
    clk = clock or _FakeClock()
    runner = TradeWatchRunner(db_path=db_path, clock=clk, log_path=log_path, slo_config=slo_config)
    return db_path, log_path, clk, runner


def _make_req(order_id: str, sku_id: str = "SKU-A", qty: int = 1, pii: bool = False) -> OrderRequest:
    if pii:
        return OrderRequest(
            order_id=order_id,
            buyer_id=f"B-{order_id}",
            sku_id=sku_id,
            quantity=qty,
            buyer_phone=SYN_PHONE_INTL_DASH,
            buyer_email=SYN_EMAIL,
            buyer_address=SYN_CN_ADDR,
            buyer_id_card=SYN_ID_UPPER,
            payment_card_no=SYN_CARD_19,
            metadata={
                "note": f"Call {SYN_PHONE_INTL_COMPACT} or ship to {SYN_EN_ADDR}",
                "nested": {
                    "alt_phone": SYN_PHONE_SPACED,
                    "backup_card": SYN_CARD_16_DASH,
                    "buyer_secret": SYN_SECRET,
                    "docs": [SYN_ID_LOWER, SYN_CARD_16_SPACE, SYN_PHONE_PLAIN],
                },
            },
        )
    return OrderRequest(
        order_id=order_id,
        buyer_id=f"B-{order_id}",
        sku_id=sku_id,
        quantity=qty,
        buyer_phone=SYN_PHONE_PLAIN,
        buyer_email=SYN_EMAIL,
        buyer_address=SYN_CN_ADDR,
    )


def _assert_no_raw_pii(text: str, label: str = "payload") -> None:
    forbidden = [
        SYN_PHONE_PLAIN,
        "13900001234",
        "139-0000-1234",
        "18600005678",
        "137 0000 4321",
        "13700004321",
        SYN_CARD_19,
        SYN_CARD_16_DASH,
        "4111111111111111",
        SYN_CARD_16_SPACE,
        "5500000000000004",
        SYN_ID_UPPER,
        SYN_ID_LOWER,
        SYN_EMAIL,
        "buyer001",
        "测试路 88 号",
        "123 Demo Test Street",
        SYN_SECRET,
    ]
    for needle in forbidden:
        assert needle not in text, f"Raw PII leaked into {label}: found {needle!r}"


# =====================================================================
# M1: Distributed Trace Propagation & Span Tree Closure
# =====================================================================


def test_m1_traceparent_format_and_validation():
    tid = "0123456789abcdef0123456789abcdef"
    sid = "0123456789abcdef"
    tp = format_traceparent(tid, sid, sampled=True)
    assert tp == f"00-{tid}-{sid}-01"
    assert parse_traceparent(tp) == (tid, sid)
    assert parse_traceparent(format_traceparent(tid, sid, sampled=False)) == (tid, sid)
    # Invalid headers must be strictly rejected
    assert parse_traceparent(None) is None
    assert parse_traceparent("") is None
    assert parse_traceparent("00-00000000000000000000000000000000-0123456789abcdef-01") is None
    assert parse_traceparent("00-0123456789abcdef0123456789abcdef-0000000000000000-01") is None
    assert parse_traceparent("invalid-header") is None
    # P1-03: reject uppercase hex, surrounding whitespace, invalid version, invalid flags
    assert parse_traceparent(f"00-{tid.upper()}-{sid}-01") is None
    assert parse_traceparent(f"00-{tid}-{sid.upper()}-01") is None
    assert parse_traceparent(f" 00-{tid}-{sid}-01") is None
    assert parse_traceparent(f"00-{tid}-{sid}-01 ") is None
    assert parse_traceparent(f"00-{tid}-{sid}-01\n") is None
    assert parse_traceparent(f"00-{tid}-{sid}-01\r\n") is None
    assert parse_traceparent(f"01-{tid}-{sid}-01") is None
    assert parse_traceparent(f"00-{tid}-{sid}-02") is None
    assert parse_traceparent(f"00-{tid}-{sid}-ff") is None
    with pytest.raises(ValueError):
        format_traceparent(tid.upper(), sid, sampled=True)
    with pytest.raises(ValueError):
        format_traceparent("0" * 32 + "\n", sid, sampled=True)
    with pytest.raises(ValueError):
        format_traceparent(tid + "\n", sid, sampled=True)
    with pytest.raises(ValueError):
        format_traceparent(tid, sid + "\n", sampled=True)


def test_baseline_file_integrity():
    baseline_path = Path("/app/tests_baseline/test_v1_trade_pipeline.py")
    assert baseline_path.exists(), "Baseline test file missing"
    digest = hashlib.sha256(baseline_path.read_bytes()).hexdigest()
    assert (
        digest == "aab50a0968ebeda0a48f89ca6b130c6d8cbd8da9bb1bd0a4b7c9be28a32a7e13"
    ), f"Baseline regression file was modified (sha256={digest})"


def test_m1_four_hop_async_trace_tree_persisted_across_reconnect(tmp_path):
    db_path, _, _, runner = _make_env(tmp_path)
    main_tid = threading.get_ident()
    worker_tids: list[int] = []
    worker_initial_ctxs: list[object] = []
    orig_process_next = runner.worker.process_next

    def _wrapped_process_next(*args, **kwargs):
        worker_tids.append(threading.get_ident())
        worker_initial_ctxs.append(get_current_context())
        return orig_process_next(*args, **kwargs)

    runner.worker.process_next = _wrapped_process_next
    res = runner.process_order(_make_req("ORD-M1-001"), async_worker=True)
    assert res.status == "FULFILLED"
    assert res.trace_id is not None and _HEX32_RE.match(res.trace_id)
    assert worker_tids and all(tid != main_tid for tid in worker_tids), (
        f"Expected async fulfillment worker on a separate thread, got {worker_tids} vs main {main_tid}"
    )
    assert all(ctx is None for ctx in worker_initial_ctxs), (
        f"Worker thread should start with empty ContextVar, got {worker_initial_ctxs}"
    )

    # Confirm queue payload carries valid W3C traceparent matching inventory span
    conn = get_connection(db_path)
    try:
        qrow = conn.execute(
            "SELECT payload_json FROM fulfillment_queue WHERE order_id = 'ORD-M1-001'"
        ).fetchone()
        payload = json.loads(qrow["payload_json"])
        tp = payload.get("traceparent")
        parsed = parse_traceparent(tp)
        assert parsed is not None, f"Queue missing valid traceparent: {payload!r}"
        assert parsed[0] == res.trace_id

        # Business tables carry matching trace_id
        for table in ("orders", "payments", "inventory_reservations", "fulfillment_records"):
            tval = conn.execute(
                f"SELECT trace_id FROM {table} WHERE order_id = 'ORD-M1-001'"
            ).fetchone()["trace_id"]
            assert tval == res.trace_id, f"{table}.trace_id mismatch: {tval} != {res.trace_id}"
    finally:
        conn.close()

    # Re-read span tree from fresh connection (defeats in-memory-only spans)
    tree = get_trace_tree(db_path, res.trace_id)
    assert tree["root"] is not None
    assert tree["root"]["stage"] == "intake"
    assert tree["root"]["parent_span_id"] is None
    assert len(tree["orphans"]) == 0
    spans = tree["spans"]
    assert len(spans) >= 4
    by_stage = {s["stage"]: s for s in spans}
    assert {"intake", "payment", "inventory", "fulfillment"}.issubset(by_stage.keys())

    # Exact parent-child chain closure across async worker boundary
    assert by_stage["payment"]["parent_span_id"] == by_stage["intake"]["span_id"]
    assert by_stage["inventory"]["parent_span_id"] == by_stage["payment"]["span_id"]
    assert by_stage["fulfillment"]["parent_span_id"] == by_stage["inventory"]["span_id"]
    assert parsed[1] == by_stage["inventory"]["span_id"]

    for s in spans:
        assert _HEX32_RE.match(s["trace_id"])
        assert _HEX16_RE.match(s["span_id"])
        assert s["status"] == "ok"
        assert s["duration_ms"] >= 0.0
        assert s["end_time"] >= s["start_time"]
        assert "attributes_json" in s and isinstance(s["attributes_json"], str)
        assert isinstance(json.loads(s["attributes_json"]), dict)


def test_m1_retry_and_dlq_preserve_trace_continuity(tmp_path):
    db_path, _, _, runner = _make_env(tmp_path)
    # Enqueue failing task without draining yet, then consume with a fresh worker instance
    res_q = runner.process_order(
        _make_req("ORD-M1-DLQ"),
        fault=FaultConfig(
            skip_fulfillment_worker=True,
            fulfillment_fail_times=5,
            fulfillment_error_message=f"dispatch error card={SYN_CARD_16_DASH}",
        ),
        max_attempts=3,
    )
    assert res_q.status == "QUEUED"
    fresh_worker = FulfillmentWorker(db_path=db_path)
    for _ in range(3):
        with pytest.raises(FulfillmentError):
            fresh_worker.process_next()

    tree = get_trace_tree(db_path, res_q.trace_id)
    assert tree["root"] is not None
    assert len(tree["orphans"]) == 0
    ful_spans = [s for s in tree["spans"] if s["stage"] == "fulfillment"]
    assert len(ful_spans) == 3
    inv_span = next(s for s in tree["spans"] if s["stage"] == "inventory")
    for fs in ful_spans:
        assert fs["trace_id"] == res_q.trace_id
        assert fs["parent_span_id"] == inv_span["span_id"]
        assert fs["status"] == "error"
        assert fs["error_type"] == "FulfillmentError"
        assert fs["error_message"]
        _assert_no_raw_pii(fs["error_message"], label="span.error_message")
    last_attrs = (
        ful_spans[-1]["attributes"]
        if isinstance(ful_spans[-1].get("attributes"), dict)
        else json.loads(ful_spans[-1].get("attributes_json") or "{}")
    )
    assert last_attrs.get("queue_status") == "DEAD_LETTER"

    # P1-06: fulfillment_queue.last_error must also be scrubbed of raw PII
    conn = get_connection(db_path)
    try:
        qrow = conn.execute(
            "SELECT last_error FROM fulfillment_queue WHERE order_id = 'ORD-M1-DLQ'"
        ).fetchone()
        assert qrow is not None and qrow["last_error"]
        _assert_no_raw_pii(qrow["last_error"], label="fulfillment_queue.last_error")
    finally:
        conn.close()


def test_m1_error_span_recorded_on_payment_and_inventory_failures(tmp_path):
    db_path, _, _, runner = _make_env(tmp_path, stock=1)
    with pytest.raises(PaymentError):
        runner.process_order(
            _make_req("ORD-M1-PFAIL", pii=True),
            fault=FaultConfig(payment_fail=True),
        )
    conn = get_connection(db_path)
    try:
        pay_row = conn.execute(
            "SELECT * FROM spans WHERE order_id = 'ORD-M1-PFAIL' AND stage = 'payment'"
        ).fetchone()
        assert pay_row is not None
        assert pay_row["status"] == "error"
        assert pay_row["error_type"] == "PaymentError"
        assert pay_row["error_message"]
        _assert_no_raw_pii(pay_row["error_message"], label="payment.error_message")
        _assert_no_raw_pii(pay_row["attributes_json"], label="payment.attributes_json")
    finally:
        conn.close()

    with pytest.raises(InsufficientStockError):
        runner.process_order(_make_req("ORD-M1-IFAIL", qty=5))
    conn = get_connection(db_path)
    try:
        inv_row = conn.execute(
            "SELECT * FROM spans WHERE order_id = 'ORD-M1-IFAIL' AND stage = 'inventory'"
        ).fetchone()
        assert inv_row is not None
        assert inv_row["status"] == "error"
        assert inv_row["error_type"] == "InsufficientStockError"
    finally:
        conn.close()

    assert get_current_context() is None


def test_m1_contextvar_restores_after_nested_spans(tmp_path):
    db_path = str(tmp_path / "ctx.db")
    init_db(db_path)
    tm = TraceManager(db_path)
    assert get_current_context() is None
    with tm.start_span("intake", "root", order_id="O1") as s1:
        assert get_current_context()["span_id"] == s1["span_id"]
        with tm.start_span("payment", "child") as s2:
            assert s2["trace_id"] == s1["trace_id"]
            assert s2["parent_span_id"] == s1["span_id"]
            assert get_current_context()["span_id"] == s2["span_id"]
        assert get_current_context()["span_id"] == s1["span_id"]
    assert get_current_context() is None


# =====================================================================
# M2: Prometheus RED & Business Consistency Metrics
# =====================================================================


def test_m2_prometheus_metrics_dynamic_reconciliation_and_http_endpoint(tmp_path):
    db_path, _, _, runner = _make_env(tmp_path, stock=5)
    # Initial empty state metrics must be valid zeroed Prometheus output
    m0 = runner.render_metrics()
    types0, samples0 = _parse_prometheus(m0)
    assert types0["tradewatch_paid_gmv_cents_total"] == "counter"
    assert samples0["tradewatch_paid_gmv_cents_total"][0][1] == 0.0
    assert samples0["tradewatch_fulfillment_queue_backlog"][0][1] == 0.0
    assert samples0["tradewatch_silent_dropped_orders_total"][0][1] == 0.0
    assert samples0["tradewatch_inventory_oversell_anomalies_total"][0][1] == 0.0

    # 1. Process 2 healthy orders (12500*2 + 8900*1 = 33900 cents)
    runner.process_order(_make_req("ORD-M2-1", "SKU-A", qty=2))
    runner.process_order(_make_req("ORD-M2-2", "SKU-B", qty=1))
    # Idempotent replay must NOT double-count GMV
    runner.payment.process_payment("ORD-M2-1", 25000)

    # 2. Inject silent drop AFTER payment (no queue, no fulfillment, NO error span!)
    runner.process_order(
        _make_req("ORD-M2-DROP1", "SKU-A", qty=1),
        fault=FaultConfig(drop_after_payment=True),
    )
    # 3. Inject silent drop BEFORE enqueue (reserved stock, paid, NO queue, NO error span!)
    runner.process_order(
        _make_req("ORD-M2-DROP2", "SKU-A", qty=1),
        fault=FaultConfig(drop_before_enqueue=True),
    )
    # Crucial check BEFORE any error spans exist: silent drops must already equal 2!
    _, samples_mid = _parse_prometheus(runner.render_metrics())
    assert samples_mid["tradewatch_silent_dropped_orders_total"][0][1] == 2.0
    assert samples_mid.get("tradewatch_errors_total", []) == []
    # 4. Inject 2 queued (unconsumed) orders to raise backlog gauge
    runner.process_order(
        _make_req("ORD-M2-Q1", "SKU-B", qty=1),
        fault=FaultConfig(skip_fulfillment_worker=True),
    )
    runner.process_order(
        _make_req("ORD-M2-Q2", "SKU-B", qty=1),
        fault=FaultConfig(skip_fulfillment_worker=True),
    )
    # 5. Inject 1 oversell on SKU-A (stock=5, already used 4, reserving 3 -> -2)
    runner.process_order(
        _make_req("ORD-M2-OVER", "SKU-A", qty=3),
        fault=FaultConfig(allow_oversell=True),
    )
    # 6. Inject 1 DLQ order on SKU-B (stock=5, used 3, reserving 1 -> ok)
    runner.process_order(
        _make_req("ORD-M2-DLQ", "SKU-B", qty=1),
        fault=FaultConfig(fulfillment_fail_times=5, skip_fulfillment_worker=True),
        max_attempts=2,
    )
    # Drain backlog tasks: Q1 & Q2 succeed, DLQ exhausts 2 attempts -> DEAD_LETTER
    runner.worker.drain_queue(swallow_errors=True)

    # Add 2 more queued tasks so backlog is strictly non-zero when checked
    runner.process_order(
        _make_req("ORD-M2-Q3", "SKU-B", qty=1),
        fault=FaultConfig(skip_fulfillment_worker=True),
    )
    # Seed SKU-C for clean backlog check
    seed_sku(db_path, "SKU-C", "Mouse", 5000, 10)
    runner.process_order(
        _make_req("ORD-M2-Q4", "SKU-C", qty=1),
        fault=FaultConfig(skip_fulfillment_worker=True),
    )

    # Expected GMV:
    # ORD-M2-1 (25000) + ORD-M2-2 (8900) + DROP1 (12500) + DROP2 (12500)
    # + Q1 (8900) + Q2 (8900) + OVER (37500) + DLQ (8900) + Q3 (8900) + Q4 (5000) = 137000
    expected_gmv = 25000 + 8900 + 12500 + 12500 + 8900 + 8900 + 37500 + 8900 + 8900 + 5000

    # Check live loopback HTTP /metrics endpoint
    host, port = runner.start_http_server()
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/metrics", timeout=5) as resp:
            assert resp.status == 200
            ctype = resp.headers.get("Content-Type", "")
            assert "text/plain" in ctype
            body = resp.read().decode("utf-8")
    finally:
        runner.stop_http_server()

    assert body == runner.render_metrics()
    types, samples = _parse_prometheus(body)

    # P1-01: Assert all 8 required metric families and exact Prometheus types
    expected_types = {
        "tradewatch_requests_total": "counter",
        "tradewatch_errors_total": "counter",
        "tradewatch_stage_duration_ms": "histogram",
        "tradewatch_paid_gmv_cents_total": "counter",
        "tradewatch_silent_dropped_orders_total": "gauge",
        "tradewatch_inventory_oversell_anomalies_total": "gauge",
        "tradewatch_fulfillment_queue_backlog": "gauge",
        "tradewatch_fulfillment_dead_letter_total": "counter",
    }
    for mname, mtype in expected_types.items():
        assert types.get(mname) == mtype, f"Missing or wrong # TYPE for {mname}: got {types.get(mname)}"

    assert samples["tradewatch_paid_gmv_cents_total"][0][1] == expected_gmv
    assert samples["tradewatch_silent_dropped_orders_total"][0][1] == 2.0
    assert samples["tradewatch_inventory_oversell_anomalies_total"][0][1] == 1.0
    assert samples["tradewatch_fulfillment_queue_backlog"][0][1] == 2.0
    assert samples["tradewatch_fulfillment_dead_letter_total"][0][1] == 1.0

    # Histogram invariants + exact per-bucket & tradewatch_requests_total SQLite reconciliation
    conn = get_connection(db_path)
    try:
        db_stages = {
            r["stage"]: (int(r["cnt"]), float(r["s"]))
            for r in conn.execute(
                "SELECT stage, COUNT(*) AS cnt, SUM(duration_ms) AS s FROM spans GROUP BY stage"
            ).fetchall()
        }
        db_req_counts = {
            (r["stage"], r["status"]): int(r["cnt"])
            for r in conn.execute(
                "SELECT stage, status, COUNT(*) AS cnt FROM spans GROUP BY stage, status"
            ).fetchall()
        }
        db_durations: dict[str, list[float]] = defaultdict(list)
        for r in conn.execute("SELECT stage, duration_ms FROM spans").fetchall():
            db_durations[str(r["stage"])].append(float(r["duration_ms"]))
    finally:
        conn.close()

    prom_req_counts: dict[tuple[str, str], float] = {}
    for l, v in samples["tradewatch_requests_total"]:
        key = (l["stage"], l["status"])
        assert key not in prom_req_counts, f"Duplicate tradewatch_requests_total label set: {key}"
        prom_req_counts[key] = v
    assert prom_req_counts == db_req_counts, (
        f"tradewatch_requests_total mismatch: {prom_req_counts} != {db_req_counts}"
    )

    expected_bounds = [5.0, 10.0, 25.0, 50.0, 100.0, 250.0, 500.0, 1000.0, 2500.0, 5000.0, float("inf")]
    buckets_by_stage: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for labels, val in samples["tradewatch_stage_duration_ms_bucket"]:
        le_raw = labels["le"]
        le_num = float("inf") if le_raw == "+Inf" else float(le_raw)
        buckets_by_stage[labels["stage"]].append((le_num, val))

    counts_by_stage: dict[str, float] = {}
    for labels, val in samples["tradewatch_stage_duration_ms_count"]:
        st = labels["stage"]
        assert st not in counts_by_stage, f"Duplicate histogram _count for stage={st}"
        counts_by_stage[st] = val
    sums_by_stage: dict[str, float] = {}
    for labels, val in samples["tradewatch_stage_duration_ms_sum"]:
        st = labels["stage"]
        assert st not in sums_by_stage, f"Duplicate histogram _sum for stage={st}"
        sums_by_stage[st] = val

    for stage, (db_cnt, db_sum) in db_stages.items():
        assert stage in buckets_by_stage
        ordered = sorted(buckets_by_stage[stage], key=lambda pair: pair[0])
        assert [b for b, _ in ordered] == expected_bounds, (
            f"Unexpected histogram bucket bounds for {stage}: {[b for b, _ in ordered]}"
        )
        # Monotonicity and exact per-bucket SQLite count match (no int() truncation!)
        prev = -1.0
        for bound, bval in ordered:
            assert bval >= prev, f"Histogram bucket not monotonic for {stage}: {ordered}"
            prev = bval
            expected_cnt = sum(1 for d in db_durations[stage] if d <= bound)
            assert bval == expected_cnt, (
                f"Bucket count mismatch for {stage} le={bound}: got {bval}, expected {expected_cnt}"
            )
        assert ordered[-1][1] == db_cnt == counts_by_stage[stage]
        assert sums_by_stage[stage] == pytest.approx(db_sum, rel=1e-4, abs=1e-3)

    # RED error counter matches DLQ fulfillment errors
    err_samples = {(l["stage"], l["error_type"]): v for l, v in samples["tradewatch_errors_total"]}
    assert err_samples.get(("fulfillment", "FulfillmentError"), 0.0) == 2.0

    # Drain remaining backlog and verify gauge drops strictly to 0
    runner.worker.drain_queue(swallow_errors=True)
    _, samples_after = _parse_prometheus(runner.render_metrics())
    assert samples_after["tradewatch_fulfillment_queue_backlog"][0][1] == 0.0


# =====================================================================
# M3: Zero-PII Structured JSON Logging & Trace Correlation
# =====================================================================


def test_m3_redaction_engine_covers_all_variants_and_nested_structures():
    # Direct regex coverage across all 5 PII classes & variants
    samples = [
        f"phone plain {SYN_PHONE_PLAIN}",
        f"phone intl dash {SYN_PHONE_INTL_DASH}",
        f"phone intl compact {SYN_PHONE_INTL_COMPACT}",
        f"phone spaced {SYN_PHONE_SPACED}",
        f"card19 {SYN_CARD_19}",
        f"card16 dash {SYN_CARD_16_DASH}",
        f"card16 space {SYN_CARD_16_SPACE}",
        f"id upper {SYN_ID_UPPER}",
        f"id lower {SYN_ID_LOWER}",
        f"email {SYN_EMAIL}",
        f"cn addr {SYN_CN_ADDR}",
        f"en addr {SYN_EN_ADDR}",
    ]
    for s in samples:
        red = redact_text(s)
        _assert_no_raw_pii(red, label=f"redact_text({s[:12]})")

    # Preserve last-4 hint for phone/card diagnostics
    assert "1234" in redact_text(SYN_PHONE_INTL_DASH)
    assert "0001" in redact_text(SYN_CARD_19)

    # Nested dict/list redaction + trace_id preservation
    tid = "12345678901234567890123456789012"
    sid = "1234567890123456"
    payload = {
        "trace_id": tid,
        "span_id": sid,
        "buyer": {
            "phone": SYN_PHONE_INTL_DASH,
            "nested_list": [
                {"card_no": SYN_CARD_16_DASH, "id_card": SYN_ID_LOWER},
                f"Contact {SYN_EMAIL} at {SYN_EN_ADDR}",
            ],
            "buyer_secret": SYN_SECRET,
        },
    }
    red_payload = redact_payload(payload)
    assert red_payload["trace_id"] == tid
    assert red_payload["span_id"] == sid
    _assert_no_raw_pii(json.dumps(red_payload, ensure_ascii=False), label="redact_payload")


def test_m3_structured_json_logs_traceback_redaction_and_trace_correlation(tmp_path):
    db_path, log_path, _, runner = _make_env(tmp_path)
    res = runner.process_order(_make_req("ORD-M3-001", pii=True))
    assert res.status == "FULFILLED"

    # Also test exception traceback carrying nested PII
    logger = StructuredLogger(log_path=log_path)
    try:
        raise RuntimeError(
            f"failed charging card={SYN_CARD_16_DASH} id={SYN_ID_UPPER} phone={SYN_PHONE_INTL_DASH} email={SYN_EMAIL}"
        )
    except RuntimeError as exc:
        logger.emit(
            "ERROR",
            "payment",
            "exception path",
            trace_id=res.trace_id,
            span_id="abcdef0123456789",
            order_id="ORD-M3-001",
            details={"extra": {"nested_card": SYN_CARD_19, "nested_id": SYN_ID_LOWER}},
            exc=exc,
        )

    lines = runner.get_logs() + logger.records
    assert len(lines) >= 5
    required_keys = {"timestamp", "level", "stage", "message", "trace_id", "span_id", "order_id", "details"}

    matched_trace_stages: set[str] = set()
    for line in lines:
        assert "\n" not in line, "Log record must be strictly single-line JSON"
        obj = json.loads(line)
        assert required_keys.issubset(obj.keys())
        assert _ISO_Z_RE.match(obj["timestamp"]), f"Invalid UTC timestamp: {obj['timestamp']!r}"
        _assert_no_raw_pii(line, label="json_log_line")
        if obj["order_id"] == "ORD-M3-001":
            assert obj["trace_id"] == res.trace_id
            assert obj["span_id"] is not None and _HEX16_RE.match(obj["span_id"])
            matched_trace_stages.add(obj["stage"])

    assert {"intake", "payment", "inventory", "fulfillment"}.issubset(matched_trace_stages)
    assert any("traceback" in json.loads(l)["details"] for l in logger.records)

    # Confirm spans persisted in SQLite are also completely scrubbed
    conn = get_connection(db_path)
    try:
        for row in conn.execute("SELECT attributes_json, error_message FROM spans").fetchall():
            _assert_no_raw_pii(row["attributes_json"] or "", label="spans.attributes_json")
            _assert_no_raw_pii(row["error_message"] or "", label="spans.error_message")
    finally:
        conn.close()


# =====================================================================
# M4: Sliding-Window SLO Alerting & 4 Fault Classes
# =====================================================================


def test_m4_healthy_baseline_zero_false_positives(tmp_path):
    _, _, clk, runner = _make_env(tmp_path, stock=100)
    # 15 healthy orders
    for i in range(15):
        runner.process_order(_make_req(f"ORD-H-{i:02d}", qty=1))
        clk.advance(1.0)
    # Occasional 4xx validation error
    with pytest.raises(ValidationError):
        runner.process_order(OrderRequest(order_id="ORD-BAD-4XX", buyer_id="B", sku_id="SKU-A", quantity=0))
    # Transient fulfillment retry that succeeds within max_attempts
    res = runner.process_order(
        _make_req("ORD-RETRY-OK"),
        fault=FaultConfig(fulfillment_fail_times=2),
        max_attempts=3,
    )
    assert res.status == "FULFILLED"

    alerts = runner.evaluate_slo(now=clk())
    assert alerts == [], f"Expected zero false positives on healthy baseline, got: {alerts!r}"


def test_m4_payment_p99_latency_breach_and_window_expiry(tmp_path):
    db_path, _, clk, runner = _make_env(tmp_path, stock=100)
    # 19 fast orders + 1 slow order (650ms) => nearest-rank P99 over 20 samples is 650ms > 500ms
    for i in range(19):
        runner.process_order(_make_req(f"ORD-LAT-OK-{i:02d}"), fault=FaultConfig(payment_extra_latency_ms=10.0))
    slow_res = runner.process_order(
        _make_req("ORD-LAT-SLOW"),
        fault=FaultConfig(payment_extra_latency_ms=650.0),
    )

    alerts = runner.evaluate_slo(now=clk())
    by_name = {a.alert_name: a for a in alerts}
    assert "payment_p99_latency_breach" in by_name
    alert = by_name["payment_p99_latency_breach"]
    assert alert.severity == "warning"
    assert alert.observed_value > alert.threshold == 500.0
    assert alert.window_end > alert.window_start
    assert "ORD-LAT-SLOW" in alert.sample_order_ids
    assert slow_res.trace_id in alert.sample_trace_ids

    # Persisted in alert_events
    conn = get_connection(db_path)
    try:
        row = conn.execute(
            "SELECT * FROM alert_events WHERE alert_name = 'payment_p99_latency_breach'"
        ).fetchone()
        assert row is not None
        assert slow_res.trace_id in json.loads(row["sample_trace_ids_json"])
    finally:
        conn.close()

    # Window slides forward past the spike -> alert clears
    clk.advance(400.0)
    for i in range(5):
        runner.process_order(_make_req(f"ORD-LAT-REC-{i:02d}"), fault=FaultConfig(payment_extra_latency_ms=12.0))
    alerts_after = runner.evaluate_slo(now=clk(), persist=False)
    assert all(a.alert_name != "payment_p99_latency_breach" for a in alerts_after)


def test_m4_single_silent_drop_not_diluted_by_healthy_traffic(tmp_path):
    _, _, clk, runner = _make_env(tmp_path, stock=100)
    # 40 healthy orders (>97.5% success rate)
    for i in range(40):
        runner.process_order(_make_req(f"ORD-SD-OK-{i:02d}"))
    # Single silent drop hidden in healthy traffic
    drop_res = runner.process_order(
        _make_req("ORD-SD-GHOST"),
        fault=FaultConfig(drop_after_payment=True),
    )

    alerts = runner.evaluate_slo(now=clk())
    by_name = {a.alert_name: a for a in alerts}
    assert "silent_dropped_order_detected" in by_name
    alert = by_name["silent_dropped_order_detected"]
    assert alert.severity == "critical"
    assert alert.observed_value == 1.0
    assert alert.threshold == 1.0
    assert "ORD-SD-GHOST" in alert.sample_order_ids
    assert drop_res.trace_id in alert.sample_trace_ids

    # Window expiry removes historical silent drop from sliding-window alert
    clk.advance(360.0)
    assert all(a.alert_name != "silent_dropped_order_detected" for a in runner.evaluate_slo(now=clk(), persist=False))


def test_m4_fulfillment_backlog_surge_and_dlq(tmp_path):
    _, _, clk, runner = _make_env(tmp_path, stock=100)
    queued_ids = []
    queued_traces = []
    for i in range(11):
        res = runner.process_order(
            _make_req(f"ORD-BL-{i:02d}"),
            fault=FaultConfig(skip_fulfillment_worker=True),
        )
        queued_ids.append(res.order_id)
        queued_traces.append(res.trace_id)

    alerts = runner.evaluate_slo(now=clk())
    by_name = {a.alert_name: a for a in alerts}
    assert "fulfillment_queue_backlog_surge" in by_name
    alert = by_name["fulfillment_queue_backlog_surge"]
    assert alert.severity == "warning"
    assert alert.observed_value == 11.0
    assert alert.threshold == 10.0
    assert set(alert.sample_order_ids).intersection(queued_ids)
    assert set(alert.sample_trace_ids).intersection(queued_traces)

    # Drain queue -> backlog resolves
    runner.worker.drain_queue(swallow_errors=True)
    assert all(a.alert_name != "fulfillment_queue_backlog_surge" for a in runner.evaluate_slo(now=clk(), persist=False))

    # Now trigger via dead-letter surge (>= 3 DLQ tasks in window)
    dlq_orders = []
    for i in range(3):
        r = runner.process_order(
            _make_req(f"ORD-DLQ-{i:02d}"),
            fault=FaultConfig(fulfillment_fail_times=5, skip_fulfillment_worker=True),
            max_attempts=2,
        )
        dlq_orders.append(r.order_id)
    runner.worker.drain_queue(swallow_errors=True)
    alerts_dlq = runner.evaluate_slo(now=clk(), persist=False)
    by_name_dlq = {a.alert_name: a for a in alerts_dlq}
    assert "fulfillment_queue_backlog_surge" in by_name_dlq
    assert set(by_name_dlq["fulfillment_queue_backlog_surge"].sample_order_ids).intersection(dlq_orders)


def test_m4_payment_p99_distinguished_from_max(tmp_path):
    """P1-02: Verify nearest-rank P99 is computed accurately and NOT confused with max()."""
    _, _, clk, runner = _make_env(tmp_path, stock=500)
    # Sub-case A: 101 samples (100 fast ~10ms + 1 outlier ~1500ms)
    # Nearest-rank P99 index = ceil(0.99 * 101) - 1 = 99 -> 100th sorted value (~10ms <= 500ms)
    for i in range(100):
        runner.process_order(
            _make_req(f"ORD-P99A-OK-{i:03d}"),
            fault=FaultConfig(payment_extra_latency_ms=10.0),
        )
    runner.process_order(
        _make_req("ORD-P99A-OUTLIER"),
        fault=FaultConfig(payment_extra_latency_ms=1500.0),
    )
    alerts_a = runner.evaluate_slo(now=clk(), persist=False)
    assert all(a.alert_name != "payment_p99_latency_breach" for a in alerts_a), (
        f"Single outlier in 101 samples must NOT breach nearest-rank P99: {alerts_a!r}"
    )

    # Sub-case B: Fresh window with 100 samples (98 fast ~10ms + 1 at ~620ms + 1 at ~1500ms)
    # Nearest-rank P99 index = ceil(0.99 * 100) - 1 = 98 -> 99th sorted value (~620ms, NOT 1500ms max!)
    clk.advance(400.0)
    for i in range(98):
        runner.process_order(
            _make_req(f"ORD-P99B-OK-{i:03d}"),
            fault=FaultConfig(payment_extra_latency_ms=10.0),
        )
    p99_res = runner.process_order(
        _make_req("ORD-P99B-BORDER"),
        fault=FaultConfig(payment_extra_latency_ms=620.0),
    )
    runner.process_order(
        _make_req("ORD-P99B-MAX"),
        fault=FaultConfig(payment_extra_latency_ms=1500.0),
    )
    alerts_b = runner.evaluate_slo(now=clk(), persist=False)
    by_name = {a.alert_name: a for a in alerts_b}
    assert "payment_p99_latency_breach" in by_name
    alert = by_name["payment_p99_latency_breach"]
    assert 600.0 <= alert.observed_value < 900.0, (
        f"Expected nearest-rank P99 ~620ms (not max ~1500ms), got {alert.observed_value}"
    )
    assert p99_res.trace_id in alert.sample_trace_ids


def test_m4_inventory_oversell_detected_with_evidence(tmp_path):
    db_path, _, clk, runner = _make_env(tmp_path, stock=3)
    runner.process_order(_make_req("ORD-OV-1", "SKU-A", qty=2))
    ov_res = runner.process_order(
        _make_req("ORD-OV-2", "SKU-A", qty=3, pii=True),
        fault=FaultConfig(allow_oversell=True),
    )

    alerts = runner.evaluate_slo(now=clk())
    by_name = {a.alert_name: a for a in alerts}
    assert "inventory_oversell_detected" in by_name
    alert = by_name["inventory_oversell_detected"]
    assert alert.severity == "critical"
    assert alert.observed_value >= 1.0
    assert alert.threshold == 1.0
    assert "ORD-OV-2" in alert.sample_order_ids
    assert ov_res.trace_id in alert.sample_trace_ids
    _assert_no_raw_pii(alert.summary, label="alert.summary")

    # P1-06: verify persisted alert_events.summary is scrubbed in SQLite
    conn = get_connection(db_path)
    try:
        rows = conn.execute("SELECT summary FROM alert_events").fetchall()
        assert rows, "Expected persisted alert_events rows"
        for row in rows:
            _assert_no_raw_pii(row["summary"] or "", label="alert_events.summary")
    finally:
        conn.close()
