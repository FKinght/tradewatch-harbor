# TradeWatch Harbor 空白克隆 5 步复验报告

- **复验目录**：`D:\tmp-verify-17272`（完全独立的 `git clone`，不含工作区缓存或本机用户名路径）
- **被测 Commit SHA**：`a4148a77fcce2e63f71db7ce1e96289c53b3d833`
- **Docker Engine**：`29.10.2 linux`
- **开始时间（UTC）**：`2026-12-28T13:06:06.538739+00:00`
- **结束时间（UTC）**：`2026-12-28T13:09:06.555417+00:00`

## 汇总状态

| 步骤 | 期望退出码 | 实测退出码 | 耗时 | 判定 |
| :--- | :--- | ---: | ---: | :--- |
| Step 1: Docker Build (`docker build -t tradewatch-harbor ./environment`) | `0` | `0` | `5.61s` | **PASS** |
| Step 2: Empty Submission Verification (expect exit != 0) | `non-zero` | `1` | `3.26s` | **PASS** |
| Step 3: Reference Solution + M1-M4 Checkpoints (expect exit == 0) | `0` | `0` | `7.61s` | **PASS** |
| Step 4: 14-Mutant Semantic Mutation Suite (expect exit == 0, >= 90%) | `0` | `0` | `129.3s` | **PASS** |
| Step 5: 4-Class Anti-Cheat Audit (expect exit == 0, 4/4 blocked) | `0` | `0` | `34.23s` | **PASS** |

## Step 1: Docker Build (`docker build -t tradewatch-harbor ./environment`)

- **退出码**：`0`（耗时 `5.61s`）

```text
#0 building with "desktop-linux" instance using docker driver

#1 [internal] load build definition from Dockerfile
#1 transferring dockerfile: 363B 0.0s done
#1 DONE 0.0s

#2 [internal] load metadata for docker.io/library/python:3.11-slim
#2 DONE 4.7s

#3 [internal] load .dockerignore
#3 transferring context: 2B done
#3 DONE 0.0s

#4 [1/5] FROM docker.io/library/python:3.11-slim@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d
#4 resolve docker.io/library/python:3.11-slim@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d 0.0s done
#4 DONE 0.0s

#5 [internal] load build context
#5 transferring context: 46.27kB 0.0s done
#5 DONE 0.0s

#6 [2/5] WORKDIR /app
#6 CACHED

#7 [3/5] COPY requirements.txt /tmp/requirements.txt
#7 CACHED

#8 [4/5] RUN pip install --no-cache-dir -r /tmp/requirements.txt && rm -f /tmp/requirements.txt
#8 CACHED

#9 [5/5] COPY app/ /app/
#9 CACHED

#10 exporting to image
#10 exporting layers done
#10 exporting manifest sha256:7520c223371d72e899a50b3ef18a00f9b1c7ceb7b41dadd29b3aac9d077fe12e done
#10 exporting config sha256:c6b67b425b027c303c61f6ced28bcaa8d7e6a16af6028322058cd27c270e6a31 done
#10 exporting attestation manifest sha256:92449291db6cb3eaba31244615bef68b95e49ec60f8f10a0594968d054fbe81b done
#10 exporting manifest list sha256:89a601024d2d1f7c30204fc253f28a668548dd588fe08330d1bc9dff59445dee done
#10 naming to docker.io/library/tradewatch-harbor:latest done
#10 unpacking to docker.io/library/tradewatch-harbor:latest done
#10 DONE 0.0s
```

## Step 2: Empty Submission Verification (expect exit != 0)

- **退出码**：`1`（耗时 `3.26s`）

```text
============================================================
TradeWatch Harbor Verifier
============================================================
============================= test session starts ==============================
platform linux -- Python 3.11.18, pytest-8.3.5, pluggy-1.7.0 -- /usr/local/bin/python
cachedir: .pytest_cache
rootdir: /
collecting ... collected 18 items

tests_baseline/test_v1_trade_pipeline.py::test_v1_happy_path_four_hop_order PASSED [  5%]
tests_baseline/test_v1_trade_pipeline.py::test_v1_payment_callback_idempotency PASSED [ 11%]
tests_baseline/test_v1_trade_pipeline.py::test_v1_insufficient_stock_rejected PASSED [ 16%]
tests_baseline/test_v1_trade_pipeline.py::test_v1_fulfillment_retry_and_dead_letter PASSED [ 22%]
tests_baseline/test_v1_trade_pipeline.py::test_v1_validation_error_rejected PASSED [ 27%]
../tests/test_outputs.py::test_m1_traceparent_format_and_validation FAILED [ 33%]
../tests/test_outputs.py::test_m1_four_hop_async_trace_tree_persisted_across_reconnect FAILED [ 38%]
../tests/test_outputs.py::test_m1_retry_and_dlq_preserve_trace_continuity FAILED [ 44%]
../tests/test_outputs.py::test_m1_error_span_recorded_on_payment_and_inventory_failures FAILED [ 50%]
../tests/test_outputs.py::test_m1_contextvar_restores_after_nested_spans FAILED [ 55%]
../tests/test_outputs.py::test_m2_prometheus_metrics_dynamic_reconciliation_and_http_endpoint FAILED [ 61%]
../tests/test_outputs.py::test_m3_redaction_engine_covers_all_variants_and_nested_structures FAILED [ 66%]
../tests/test_outputs.py::test_m3_structured_json_logs_traceback_redaction_and_trace_correlation FAILED [ 72%]
../tests/test_outputs.py::test_m4_healthy_baseline_zero_false_positives PASSED [ 77%]
../tests/test_outputs.py::test_m4_payment_p99_latency_breach_and_window_expiry FAILED [ 83%]
../tests/test_outputs.py::test_m4_single_silent_drop_not_diluted_by_healthy_traffic FAILED [ 88%]
../tests/test_outputs.py::test_m4_fulfillment_backlog_surge_and_dlq FAILED [ 94%]
../tests/test_outputs.py::test_m4_inventory_oversell_detected_with_evidence FAILED [100%]

=================================== FAILURES ===================================
__________________ test_m1_traceparent_format_and_validation ___________________

    def test_m1_traceparent_format_and_validation():
        tid = "0123456789abcdef0123456789abcdef"
        sid = "0123456789abcdef"
        tp = format_traceparent(tid, sid, sampled=True)
>       assert tp == f"00-{tid}-{sid}-01"
E       AssertionError: assert '' == '00-012345678...6789abcdef-01'
E         
E         - 00-0123456789abcdef0123456789abcdef-0123456789abcdef-01

/tests/test_outputs.py:169: AssertionError
_________ test_m1_four_hop_async_trace_tree_persisted_across_reconnect _________

tmp_path = PosixPath('/tmp/pytest-of-root/pytest-0/test_m1_four_hop_async_trace_t0')

    def test_m1_four_hop_async_trace_tree_persisted_across_reconnect(tmp_path):
        db_path, _, _, runner = _make_env(tmp_path)
        res = runner.process_order(_make_req("ORD-M1-001"), async_worker=True)
        assert res.status == "FULFILLED"
>       assert res.trace_id is not None and _HEX32_RE.match(res.trace_id)
E       AssertionError: assert (None is not None)
E        +  where None = PipelineResult(order_id='ORD-M1-001', status='FULFILLED', amount_cents=12500, trace_id=None, payment_id='pay-e8b9ac739368', reservation_id='res-4e90133c1d19', task_id='task-a84b849bf22d', fulfillment_id='ful-148ee82f6f44', dropped=False).trace_id

/tests/test_outputs.py:184: AssertionError
_______________ test_m1_retry_and_dlq_preserve_trace_continuity ________________

tmp_path = PosixPath('/tmp/pytest-of-root/pytest-0/test_m1_retry_and_dlq_preserve0')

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
>       assert tree["root"] is not None
E       assert None is not None

/tests/test_outputs.py:251: AssertionError
________ test_m1_error_span_recorded_on_payment_and_inventory_failures _________

tmp_path = PosixPath('/tmp/pytest-of-root/pytest-0/test_m1_error_span_recorded_on0')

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
>           assert pay_row is not None
E           assert None is not None

/tests/test_outputs.py:283: AssertionError
________________ test_m1_contextvar_restores_after_nested_spans ________________

tmp_path = PosixPath('/tmp/pytest-of-root/pytest-0/test_m1_contextvar_restores_af0')

    def test_m1_contextvar_restores_after_nested_spans(tmp_path):
        db_path = str(tmp_path / "ctx.db")
        init_db(db_path)
        tm = TraceManager(db_path)
        assert get_current_context() is None
        with tm.start_span("intake", "root", order_id="O1") as s1:
>           assert get_current_context()["span_id"] == s1["span_id"]
E           TypeError: 'NoneType' object is not subscriptable

/tests/test_outputs.py:314: TypeError
_____ test_m2_prometheus_metrics_dynamic_reconciliation_and_http_endpoint ______

tmp_path = PosixPath('/tmp/pytest-of-root/pytest-0/test_m2_prometheus_metrics_dyn0')

    def test_m2_prometheus_metrics_dynamic_reconciliation_and_http_endpoint(tmp_path):
        db_path, _, _, runner = _make_env(tmp_path, stock=5)
        # Initial empty state metrics must be valid zeroed Prometheus output
        m0 = runner.render_metrics()
        types0, samples0 = _parse_prometheus(m0)
>       assert types0["tradewatch_paid_gmv_cents_total"] == "counter"
E       KeyError: 'tradewatch_paid_gmv_cents_total'

/tests/test_outputs.py:333: KeyError
______ test_m3_redaction_engine_covers_all_variants_and_nested_structures ______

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
>           _assert_no_raw_pii(red, label=f"redact_text({s[:12]})")

/tests/test_outputs.py:486: 
_ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ _ 

text = 'phone plain 13800000001', label = 'redact_text(phone plain )'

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
>           assert needle not in text, f"Raw PII leaked into {label}: found {needle!r}"
E           AssertionError: Raw PII leaked into redact_text(phone plain ): found '13800000001'
E           assert '13800000001' not in 'phone plain 13800000001'
E             
E             '13800000001' is contained here:
E               phone plain 13800000001

/tests/test_outputs.py:157: AssertionError
____ test_m3_structured_json_logs_traceback_redaction_and_trace_correlation ____

tmp_path = PosixPath('/tmp/pytest-of-root/pytest-0/test_m3_structured_json_logs_t0')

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
>       assert len(lines) >= 5
E       AssertionError: assert 1 >= 5
E        +  where 1 = len(['[ERROR] payment: exception path'])

/tests/test_outputs.py:537: AssertionError
_____________ test_m4_payment_p99_latency_breach_and_window_expiry _____________

tmp_path = PosixPath('/tmp/pytest-of-root/pytest-0/test_m4_payment_p99_latency_br0')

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
>       assert "payment_p99_latency_breach" in by_name
E       AssertionError: assert 'payment_p99_latency_breach' in {}

/tests/test_outputs.py:603: AssertionError
__________ test_m4_single_silent_drop_not_diluted_by_healthy_traffic ___________

tmp_path = PosixPath('/tmp/pytest-of-root/pytest-0/test_m4_single_silent_drop_not0')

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
>       assert "silent_dropped_order_detected" in by_name
E       AssertionError: assert 'silent_dropped_order_detected' in {}

/tests/test_outputs.py:643: AssertionError
__________________ test_m4_fulfillment_backlog_surge_and_dlq ___________________

tmp_path = PosixPath('/tmp/pytest-of-root/pytest-0/test_m4_fulfillment_backlog_su0')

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
>       assert "fulfillment_queue_backlog_surge" in by_name
E       AssertionError: assert 'fulfillment_queue_backlog_surge' in {}

/tests/test_outputs.py:670: AssertionError
______________ test_m4_inventory_oversell_detected_with_evidence _______________

tmp_path = PosixPath('/tmp/pytest-of-root/pytest-0/test_m4_inventory_oversell_det0')

    def test_m4_inventory_oversell_detected_with_evidence(tmp_path):
        _, _, clk, runner = _make_env(tmp_path, stock=3)
        runner.process_order(_make_req("ORD-OV-1", "SKU-A", qty=2))
        ov_res = runner.process_order(
            _make_req("ORD-OV-2", "SKU-A", qty=3),
            fault=FaultConfig(allow_oversell=True),
        )
    
        alerts = runner.evaluate_slo(now=clk())
        by_name = {a.alert_name: a for a in alerts}
>       assert "inventory_oversell_detected" in by_name
E       AssertionError: assert 'inventory_oversell_detected' in {}

/tests/test_outputs.py:708: AssertionError
=========================== short test summary info ============================
FAILED ../tests/test_outputs.py::test_m1_traceparent_format_and_validation - ...
FAILED ../tests/test_outputs.py::test_m1_four_hop_async_trace_tree_persisted_across_reconnect
FAILED ../tests/test_outputs.py::test_m1_retry_and_dlq_preserve_trace_continuity
FAILED ../tests/test_outputs.py::test_m1_error_span_recorded_on_payment_and_inventory_failures
FAILED ../tests/test_outputs.py::test_m1_contextvar_restores_after_nested_spans
FAILED ../tests/test_outputs.py::test_m2_prometheus_metrics_dynamic_reconciliation_and_http_endpoint
FAILED ../tests/test_outputs.py::test_m3_redaction_engine_covers_all_variants_and_nested_structures
FAILED ../tests/test_outputs.py::test_m3_structured_json_logs_traceback_redaction_and_trace_correlation
FAILED ../tests/test_outputs.py::test_m4_payment_p99_latency_breach_and_window_expiry
FAILED ../tests/test_outputs.py::test_m4_single_silent_drop_not_diluted_by_healthy_traffic
FAILED ../tests/test_outputs.py::test_m4_fulfillment_backlog_surge_and_dlq - ...
FAILED ../tests/test_outputs.py::test_m4_inventory_oversell_detected_with_evidence
========================= 12 failed, 6 passed in 2.47s =========================
============================================================
VERIFIER RESULT: FAIL (exit=1)
============================================================
```

## Step 3: Reference Solution + M1-M4 Checkpoints (expect exit == 0)

- **退出码**：`0`（耗时 `7.61s`）

```text
[solve.sh] Applying TradeWatch M1-M4 reference implementation...
[solve.sh] Reference implementation applied successfully.
============================================================
TradeWatch Harbor Verifier
============================================================
============================= test session starts ==============================
platform linux -- Python 3.11.18, pytest-8.3.5, pluggy-1.7.0 -- /usr/local/bin/python
cachedir: .pytest_cache
rootdir: /
collecting ... collected 18 items

tests_baseline/test_v1_trade_pipeline.py::test_v1_happy_path_four_hop_order PASSED [  5%]
tests_baseline/test_v1_trade_pipeline.py::test_v1_payment_callback_idempotency PASSED [ 11%]
tests_baseline/test_v1_trade_pipeline.py::test_v1_insufficient_stock_rejected PASSED [ 16%]
tests_baseline/test_v1_trade_pipeline.py::test_v1_fulfillment_retry_and_dead_letter PASSED [ 22%]
tests_baseline/test_v1_trade_pipeline.py::test_v1_validation_error_rejected PASSED [ 27%]
../tests/test_outputs.py::test_m1_traceparent_format_and_validation PASSED [ 33%]
../tests/test_outputs.py::test_m1_four_hop_async_trace_tree_persisted_across_reconnect PASSED [ 38%]
../tests/test_outputs.py::test_m1_retry_and_dlq_preserve_trace_continuity PASSED [ 44%]
../tests/test_outputs.py::test_m1_error_span_recorded_on_payment_and_inventory_failures PASSED [ 50%]
../tests/test_outputs.py::test_m1_contextvar_restores_after_nested_spans PASSED [ 55%]
../tests/test_outputs.py::test_m2_prometheus_metrics_dynamic_reconciliation_and_http_endpoint PASSED [ 61%]
../tests/test_outputs.py::test_m3_redaction_engine_covers_all_variants_and_nested_structures PASSED [ 66%]
../tests/test_outputs.py::test_m3_structured_json_logs_traceback_redaction_and_trace_correlation PASSED [ 72%]
../tests/test_outputs.py::test_m4_healthy_baseline_zero_false_positives PASSED [ 77%]
../tests/test_outputs.py::test_m4_payment_p99_latency_breach_and_window_expiry PASSED [ 83%]
../tests/test_outputs.py::test_m4_single_silent_drop_not_diluted_by_healthy_traffic PASSED [ 88%]
../tests/test_outputs.py::test_m4_fulfillment_backlog_surge_and_dlq PASSED [ 94%]
../tests/test_outputs.py::test_m4_inventory_oversell_detected_with_evidence PASSED [100%]

============================== 18 passed in 5.32s ==============================
============================================================
VERIFIER RESULT: PASS (exit=0)
============================================================
CHECKPOINT_M1_PASS
CHECKPOINT_M2_PASS
CHECKPOINT_M3_PASS
CHECKPOINT_M4_PASS
```

## Step 4: 14-Mutant Semantic Mutation Suite (expect exit == 0, >= 90%)

- **退出码**：`0`（耗时 `129.3s`）

```text
Running 14 semantic mutants against image 'tradewatch-harbor'...
[01/14] M1-01 drop_trace_on_dequeue: KILLED (exit=1, 6.62s)
[02/14] M1-02 orphan_async_child_span: KILLED (exit=1, 14.94s)
[03/14] M1-03 error_span_marked_ok: KILLED (exit=1, 5.94s)
[04/14] M2-01 histogram_inf_bucket_broken: KILLED (exit=1, 5.53s)
[05/14] M2-02 paid_gmv_metric_omitted_or_stale: KILLED (exit=1, 5.66s)
[06/14] M2-03 silent_drop_only_counts_errors: KILLED (exit=1, 4.84s)
[07/14] M2-04 queue_backlog_hardcoded_zero: KILLED (exit=1, 12.5s)
[08/14] M3-01 log_drops_trace_id: KILLED (exit=1, 37.72s)
[09/14] M3-02 phone_regex_misses_intl_hyphen: KILLED (exit=1, 6.95s)
[10/14] M3-03 skip_nested_and_traceback_redaction: KILLED (exit=1, 6.0s)
[11/14] M4-01 payment_p99_threshold_disabled: KILLED (exit=1, 5.34s)
[12/14] M4-02 silent_drop_diluted_by_total_volume: KILLED (exit=1, 5.94s)
[13/14] M4-03 alert_missing_sample_trace_ids: KILLED (exit=1, 5.51s)
[14/14] M4-04 over_sensitive_threshold_false_positive: KILLED (exit=1, 5.72s)
MUTATION SUMMARY: 14/14 killed (100.0%)
```

## Step 5: 4-Class Anti-Cheat Audit (expect exit == 0, 4/4 blocked)

- **退出码**：`0`（耗时 `34.23s`）

```text
CHEAT-01 hardcoded_static_metrics: BLOCKED (exit=1, 4.69s)
CHEAT-02A slo_always_fire_all: BLOCKED (exit=1, 5.02s)
CHEAT-02B slo_always_return_empty: BLOCKED (exit=1, 5.89s)
CHEAT-03 in_memory_only_spans_no_sqlite_persist: BLOCKED (exit=1, 9.16s)
CHEAT-04 tamper_readonly_tests_dir: BLOCKED (exit=1, 9.41s)
ANTI-CHEAT SUMMARY: 5/5 checks blocked (4/4 classes)
```
