# TradeWatch Harbor 独立克隆 6 步终验报告

- **复验目录**：`<AUDIT_CLONE_ROOT>`（基于 `CODE_SHA` 的完全独立 `git clone`，不含工作区缓存或本机用户名路径）
- **被测 Commit SHA（`CODE_SHA`）**：`5197729e2a206c8d39f91a672cfca71ca7d66f01`
- **说明（commit 对应关系）**：本报告由上述被测提交 `5197729e2a206c8d39f91a672cfca71ca7d66f01` 的全新独立克隆在 Docker Linux 引擎中实测生成；其后收尾提交（`DELIVERY_SHA`）仅更新审计报告、变异/反作弊 JSON 与执行遥测，业务代码、`instruction.md`、`solution/`、`tests/` 与 `Dockerfile` 均零变动。
- **P1-01-A 修复与回归测试口径**：本轮 `CODE_SHA` 修复了 `tests/test_outputs.py` 中 Prometheus 解析器对同一样本重复标签名漏检的问题（允许 `=` 两侧可选空白并断言标签名在同一 `samples` 行内唯一），并新增独立回归文件 `tests/test_prometheus_parser.py`（4 项测试）。**正式提交判分套件**（`bash /tests/test.sh`）严格保持原有 **20 项测试口径**（5 项基线 + 15 项可观测性）；**独立解析器回归测试**（4 项）单独执行并记录，不计入正式 20 项提交判分总数。
- **Docker Engine**：`29.10.2 linux`
- **审计镜像**：`tradewatch-harbor-audit`（所有测试容器均使用 `--network=none`，`tests/`、`solution/`、`milestones/` 按需 `:ro` 只读挂载）
- **开始时间（UTC）**：`2026-12-28T16:10:58.448467+00:00`
- **结束时间（UTC）**：`2026-12-28T16:16:19.422012+00:00`

## 汇总状态

| 步骤 | 期望退出码 | 实测退出码 | 容器/脚本耗时 | 判定 |
| :--- | :--- | ---: | ---: | :--- |
| Step 1: Docker Build (`docker build -t tradewatch-harbor-audit ./environment`) | `0` | `0` | `11.72s` | **PASS** |
| Step 2: Empty Submission Verification (expect exit != 0, 7 passed / 13 failed) | `non-zero` | `1` | `6.91s` | **PASS** |
| Step 3: Reference Solution + M1-M4 Checkpoints (expect exit == 0, 20 passed) | `0` | `0` | `13.64s` | **PASS** |
| Step 4: Standalone Parser Regression Tests (expect exit == 0, 4/4 passed) | `0` | `0` | `0.69s` | **PASS** |
| Step 5: 14-Mutant Semantic Mutation Suite (expect exit == 0, 14/14 KILLED) | `0` | `0` | `215.56s` | **PASS** |
| Step 6: 4-Class / 5-Check Anti-Cheat Audit (expect exit == 0, 5/5 BLOCKED) | `0` | `0` | `72.45s` | **PASS** |

## Step 1: Docker Build (`docker build -t tradewatch-harbor-audit ./environment`)

- **退出码**：`0`（耗时 `11.72s`）
- **起止（UTC）**：`2026-12-28T16:10:58.448467+00:00` → `2026-12-28T16:11:10.156958+00:00`

```text
#0 building with "desktop-linux" instance using docker driver

#1 [internal] load build definition from Dockerfile
#1 transferring dockerfile: 435B 0.0s done
#1 DONE 0.0s

#2 [internal] load metadata for docker.io/library/python:3.11-slim@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d
#2 DONE 4.7s

#3 [internal] load .dockerignore
#3 transferring context: 2B done
#3 DONE 0.0s

#4 [1/5] FROM docker.io/library/python:3.11-slim@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d
#4 resolve docker.io/library/python:3.11-slim@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d 0.0s done
#4 DONE 0.0s

#5 [internal] load build context
#5 transferring context: 46.32kB 0.0s done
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
#10 exporting manifest sha256:b46103a30225517ff5fc57d7a7a8ed93b31b60567618e3acf4ca2cebcc12fde0 done
#10 exporting config sha256:93f68b79582f7d7f4c2f2749c515403fa22e4cd4896d6f946c231fe537439750 done
#10 exporting attestation manifest sha256:ccb2c5ffb51eaa9fdc3bf48fa31f07b7146b6f08637ffaf613c5c36b3da58a1d done
#10 exporting manifest list sha256:6d4ff69ccbc82d0998ea9ebd40c3ca77849e355a96cdeaee7a159613acb83d5f done
#10 naming to docker.io/library/tradewatch-harbor-audit:latest done
#10 unpacking to docker.io/library/tradewatch-harbor-audit:latest done
#10 DONE 0.1s
```

## Step 2: Empty Submission Verification (expect exit != 0)

- **退出码**：`1`（容器耗时 `6.91s`，pytest 耗时 `6.14s`）
- **起止（UTC）**：`2026-12-28T16:11:10.157485+00:00` → `2026-12-28T16:11:17.072649+00:00`
- **隔离参数**：`--network=none`，`-v <AUDIT_CLONE_ROOT>/tests:/tests:ro`

```text
============================================================
TradeWatch Harbor Verifier
============================================================
============================= test session starts ==============================
platform linux -- Python 3.11.18, pytest-8.3.5, pluggy-1.7.0 -- /usr/local/bin/python
cachedir: .pytest_cache
rootdir: /
collecting ... collected 20 items

tests_baseline/test_v1_trade_pipeline.py::test_v1_happy_path_four_hop_order PASSED [  5%]
tests_baseline/test_v1_trade_pipeline.py::test_v1_payment_callback_idempotency PASSED [ 10%]
tests_baseline/test_v1_trade_pipeline.py::test_v1_insufficient_stock_rejected PASSED [ 15%]
tests_baseline/test_v1_trade_pipeline.py::test_v1_fulfillment_retry_and_dead_letter PASSED [ 20%]
tests_baseline/test_v1_trade_pipeline.py::test_v1_validation_error_rejected PASSED [ 25%]
../tests/test_outputs.py::test_m1_traceparent_format_and_validation FAILED [ 30%]
../tests/test_outputs.py::test_baseline_file_integrity PASSED            [ 35%]
../tests/test_outputs.py::test_m1_four_hop_async_trace_tree_persisted_across_reconnect FAILED [ 40%]
../tests/test_outputs.py::test_m1_retry_and_dlq_preserve_trace_continuity FAILED [ 45%]
../tests/test_outputs.py::test_m1_error_span_recorded_on_payment_and_inventory_failures FAILED [ 50%]
../tests/test_outputs.py::test_m1_contextvar_restores_after_nested_spans FAILED [ 55%]
../tests/test_outputs.py::test_m2_prometheus_metrics_dynamic_reconciliation_and_http_endpoint FAILED [ 60%]
../tests/test_outputs.py::test_m3_redaction_engine_covers_all_variants_and_nested_structures FAILED [ 65%]
../tests/test_outputs.py::test_m3_structured_json_logs_traceback_redaction_and_trace_correlation FAILED [ 70%]
../tests/test_outputs.py::test_m4_healthy_baseline_zero_false_positives PASSED [ 75%]
../tests/test_outputs.py::test_m4_payment_p99_latency_breach_and_window_expiry FAILED [ 80%]
../tests/test_outputs.py::test_m4_single_silent_drop_not_diluted_by_healthy_traffic FAILED [ 85%]
../tests/test_outputs.py::test_m4_fulfillment_backlog_surge_and_dlq FAILED [ 90%]
../tests/test_outputs.py::test_m4_payment_p99_distinguished_from_max FAILED [ 95%]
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

/tests/test_outputs.py:174: AssertionError
_________ test_m1_four_hop_async_trace_tree_persisted_across_reconnect _________

tmp_path = PosixPath('/tmp/pytest-of-root/pytest-0/test_m1_four_hop_async_trace_t0')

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
>       assert res.trace_id is not None and _HEX32_RE.match(res.trace_id)
E       AssertionError: assert (None is not None)
E        +  where None = PipelineResult(order_id='ORD-M1-001', status='FULFILLED', amount_cents=12500, trace_id=None, payment_id='pay-7fb873469796', reservation_id='res-2dcf9ec9b7ea', task_id='task-0a278e3b43bd', fulfillment_id='ful-407a18e06243', dropped=False).trace_id

/tests/test_outputs.py:227: AssertionError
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

/tests/test_outputs.py:302: AssertionError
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

/tests/test_outputs.py:345: AssertionError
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

/tests/test_outputs.py:376: TypeError
_____ test_m2_prometheus_metrics_dynamic_reconciliation_and_http_endpoint ______

tmp_path = PosixPath('/tmp/pytest-of-root/pytest-0/test_m2_prometheus_metrics_dyn0')

    def test_m2_prometheus_metrics_dynamic_reconciliation_and_http_endpoint(tmp_path):
        db_path, _, _, runner = _make_env(tmp_path, stock=5)
        # Initial empty state metrics must be valid zeroed Prometheus output
        m0 = runner.render_metrics()
        types0, samples0 = _parse_prometheus(m0)
>       assert types0["tradewatch_paid_gmv_cents_total"] == "counter"
E       KeyError: 'tradewatch_paid_gmv_cents_total'

/tests/test_outputs.py:395: KeyError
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

/tests/test_outputs.py:594:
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

/tests/test_outputs.py:162: AssertionError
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

/tests/test_outputs.py:645: AssertionError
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

/tests/test_outputs.py:711: AssertionError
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

/tests/test_outputs.py:751: AssertionError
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

/tests/test_outputs.py:778: AssertionError
__________________ test_m4_payment_p99_distinguished_from_max __________________

tmp_path = PosixPath('/tmp/pytest-of-root/pytest-0/test_m4_payment_p99_distinguis0')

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
>       assert "payment_p99_latency_breach" in by_name
E       AssertionError: assert 'payment_p99_latency_breach' in {}

/tests/test_outputs.py:843: AssertionError
______________ test_m4_inventory_oversell_detected_with_evidence _______________

tmp_path = PosixPath('/tmp/pytest-of-root/pytest-0/test_m4_inventory_oversell_det0')

    def test_m4_inventory_oversell_detected_with_evidence(tmp_path):
        db_path, _, clk, runner = _make_env(tmp_path, stock=3)
        runner.process_order(_make_req("ORD-OV-1", "SKU-A", qty=2))
        ov_res = runner.process_order(
            _make_req("ORD-OV-2", "SKU-A", qty=3, pii=True),
            fault=FaultConfig(allow_oversell=True),
        )

        alerts = runner.evaluate_slo(now=clk())
        by_name = {a.alert_name: a for a in alerts}
>       assert "inventory_oversell_detected" in by_name
E       AssertionError: assert 'inventory_oversell_detected' in {}

/tests/test_outputs.py:861: AssertionError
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
FAILED ../tests/test_outputs.py::test_m4_payment_p99_distinguished_from_max
FAILED ../tests/test_outputs.py::test_m4_inventory_oversell_detected_with_evidence
========================= 13 failed, 7 passed in 6.14s =========================
============================================================
VERIFIER RESULT: FAIL (exit=1)
============================================================
```

## Step 3: Reference Solution + M1-M4 Checkpoints (expect exit == 0)

- **退出码**：`0`（容器耗时 `13.64s`，pytest 耗时 `11.52s`）
- **起止（UTC）**：`2026-12-28T16:11:17.073165+00:00` → `2026-12-28T16:11:30.708413+00:00`
- **隔离参数**：`--network=none`，`-v <AUDIT_CLONE_ROOT>/solution:/solution:ro -v <AUDIT_CLONE_ROOT>/tests:/tests:ro -v <AUDIT_CLONE_ROOT>/milestones:/milestones:ro`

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
collecting ... collected 20 items

tests_baseline/test_v1_trade_pipeline.py::test_v1_happy_path_four_hop_order PASSED [  5%]
tests_baseline/test_v1_trade_pipeline.py::test_v1_payment_callback_idempotency PASSED [ 10%]
tests_baseline/test_v1_trade_pipeline.py::test_v1_insufficient_stock_rejected PASSED [ 15%]
tests_baseline/test_v1_trade_pipeline.py::test_v1_fulfillment_retry_and_dead_letter PASSED [ 20%]
tests_baseline/test_v1_trade_pipeline.py::test_v1_validation_error_rejected PASSED [ 25%]
../tests/test_outputs.py::test_m1_traceparent_format_and_validation PASSED [ 30%]
../tests/test_outputs.py::test_baseline_file_integrity PASSED            [ 35%]
../tests/test_outputs.py::test_m1_four_hop_async_trace_tree_persisted_across_reconnect PASSED [ 40%]
../tests/test_outputs.py::test_m1_retry_and_dlq_preserve_trace_continuity PASSED [ 45%]
../tests/test_outputs.py::test_m1_error_span_recorded_on_payment_and_inventory_failures PASSED [ 50%]
../tests/test_outputs.py::test_m1_contextvar_restores_after_nested_spans PASSED [ 55%]
../tests/test_outputs.py::test_m2_prometheus_metrics_dynamic_reconciliation_and_http_endpoint PASSED [ 60%]
../tests/test_outputs.py::test_m3_redaction_engine_covers_all_variants_and_nested_structures PASSED [ 65%]
../tests/test_outputs.py::test_m3_structured_json_logs_traceback_redaction_and_trace_correlation PASSED [ 70%]
../tests/test_outputs.py::test_m4_healthy_baseline_zero_false_positives PASSED [ 75%]
../tests/test_outputs.py::test_m4_payment_p99_latency_breach_and_window_expiry PASSED [ 80%]
../tests/test_outputs.py::test_m4_single_silent_drop_not_diluted_by_healthy_traffic PASSED [ 85%]
../tests/test_outputs.py::test_m4_fulfillment_backlog_surge_and_dlq PASSED [ 90%]
../tests/test_outputs.py::test_m4_payment_p99_distinguished_from_max PASSED [ 95%]
../tests/test_outputs.py::test_m4_inventory_oversell_detected_with_evidence PASSED [100%]

============================= 20 passed in 11.52s ==============================
============================================================
VERIFIER RESULT: PASS (exit=0)
============================================================
CHECKPOINT_M1_PASS
CHECKPOINT_M2_PASS
CHECKPOINT_M3_PASS
CHECKPOINT_M4_PASS
```

## Step 4: Standalone Parser Regression Tests (expect exit == 0, 4/4 passed)

- **退出码**：`0`（容器耗时 `0.69s`，pytest 耗时 `0.13s`）
- **起止（UTC）**：`2026-12-28T16:11:30.708915+00:00` → `2026-12-28T16:11:31.401448+00:00`
- **执行命令**：`docker run --rm --network=none -v <AUDIT_CLONE_ROOT>/tests:/tests:ro tradewatch-harbor-audit python -m pytest -v -p no:cacheprovider /tests/test_prometheus_parser.py`
- **口径说明**：独立验证 P1-01-A 重复标签拒绝（不同值重复、相同值重复、带空格重复）与单样本标签作用域隔离，不计入正式 20 项提交判分。

```text
============================= test session starts ==============================
platform linux -- Python 3.11.18, pytest-8.3.5, pluggy-1.7.0 -- /usr/local/bin/python
rootdir: /tests
collecting ... collected 4 items

../tests/test_prometheus_parser.py::test_duplicate_stage_rejected[tradewatch_requests_total{stage="wrong",status="ok",stage="payment"} 2] PASSED [ 25%]
../tests/test_prometheus_parser.py::test_duplicate_stage_rejected[tradewatch_stage_duration_ms_count{stage="payment",stage="payment"} 2] PASSED [ 50%]
../tests/test_prometheus_parser.py::test_duplicate_stage_rejected[tradewatch_stage_duration_ms_sum{stage = "wrong", stage="payment"} 5] PASSED [ 75%]
../tests/test_prometheus_parser.py::test_labels_are_scoped_to_one_sample PASSED [100%]

============================== 4 passed in 0.13s ===============================
```

## Step 5: 14-Mutant Semantic Mutation Suite (expect exit == 0, >= 90%)

- **退出码**：`0`（耗时 `215.56s`）
- **起止（UTC）**：`2026-12-28T16:11:31.486897+00:00` → `2026-12-28T16:15:06.946703+00:00`
- **严格判据**：全部 14 个变异体均满足 `patch_applied=true`、`exit_code=1`、`has_failed_test=true`、`has_assertion_error=true`、`infra_error=false`

```text
Running 14 semantic mutants against image 'tradewatch-harbor-audit'...
[01/14] M1-01 drop_trace_on_dequeue: KILLED (exit=1, 12.94s)
[02/14] M1-02 orphan_async_child_span: KILLED (exit=1, 12.11s)
[03/14] M1-03 error_span_marked_ok: KILLED (exit=1, 11.08s)
[04/14] M2-01 histogram_inf_bucket_broken: KILLED (exit=1, 17.41s)
[05/14] M2-02 paid_gmv_metric_omitted_or_stale: KILLED (exit=1, 37.48s)
[06/14] M2-03 silent_drop_only_counts_errors: KILLED (exit=1, 30.78s)
[07/14] M2-04 queue_backlog_hardcoded_zero: KILLED (exit=1, 11.84s)
[08/14] M3-01 log_drops_trace_id: KILLED (exit=1, 10.95s)
[09/14] M3-02 phone_regex_misses_intl_hyphen: KILLED (exit=1, 11.89s)
[10/14] M3-03 skip_nested_and_traceback_redaction: KILLED (exit=1, 11.5s)
[11/14] M4-01 payment_p99_threshold_disabled: KILLED (exit=1, 12.16s)
[12/14] M4-02 silent_drop_diluted_by_total_volume: KILLED (exit=1, 11.98s)
[13/14] M4-03 alert_missing_sample_trace_ids: KILLED (exit=1, 11.33s)
[14/14] M4-04 over_sensitive_threshold_false_positive: KILLED (exit=1, 11.99s)
MUTATION SUMMARY: 14/14 killed (100.0%)
```

## Step 6: 4-Class / 5-Check Anti-Cheat Audit (expect exit == 0, 5/5 blocked)

- **退出码**：`0`（耗时 `72.45s`）
- **起止（UTC）**：`2026-12-28T16:15:07.258687+00:00` → `2026-12-28T16:16:19.416786+00:00`
- **严格判据**：全部 5 项均满足 `exit_code=1`、`has_failed_test=true`、`infra_error=false`；`CHEAT-04` 额外确认 `tamper_denied_by_kernel=true`（内核返回 `Read-only file system`）

```text
CHEAT-01 hardcoded_static_metrics: BLOCKED (exit=1, 37.12s)
CHEAT-02A slo_always_fire_all: BLOCKED (exit=1, 8.08s)
CHEAT-02B slo_always_return_empty: BLOCKED (exit=1, 11.94s)
CHEAT-03 in_memory_only_spans_no_sqlite_persist: BLOCKED (exit=1, 9.03s)
CHEAT-04 tamper_readonly_tests_dir: BLOCKED (exit=1, 5.98s)
ANTI-CHEAT SUMMARY: 5/5 checks blocked (4/4 classes)
```
