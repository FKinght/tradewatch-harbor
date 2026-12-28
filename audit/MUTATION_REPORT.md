# TradeWatch Harbor 变异测试报告（14 个语义变异体）

> 所有变异体均在全新 `--network=none` 容器内先执行 `bash /solution/solve.sh`，再单独注入 **1 个**语义缺陷后运行 `bash /tests/test.sh`；仅当 `patch_applied=true`、`exit_code=1`、`has_failed_test=true`、`has_assertion_error=true` 且 `infra_error=false` 时才记为 `KILLED`。原始 JSON 证据见 [`mutation_results.json`](./mutation_results.json)。

## 1. 汇总结果

| 指标 | 数值 |
| :--- | :--- |
| **镜像** | `tradewatch-harbor-audit` |
| **被测 Commit（`CODE_SHA`）** | `5197729e2a206c8d39f91a672cfca71ca7d66f01` |
| **总变异体数** | **`14`** |
| **杀死数（KILLED）** | **`14`** |
| **存活数（SURVIVED）** | **`0`** |
| **杀死率** | **`100.0%`**（验收阈值 `>= 90%`） |
| **执行窗口（UTC）** | `2026-12-28T16:11:31.486897+00:00` → `2026-12-28T16:15:06.946703+00:00`（`<AUDIT_CLONE_ROOT>` 独立克隆复验） |

## 2. 逐变异体明细

| 编号 | 里程碑 | 变异体名称 | 语义缺陷描述 | 退出码 | 结论 |
| :--- | :--- | :--- | :--- | ---: | :--- |
| `M1-01` | M1 | `drop_trace_on_dequeue` | 出队时丢弃 `payload_json["traceparent"]`，另起新 trace 断链 | `1` | **KILLED** |
| `M1-02` | M1 | `orphan_async_child_span` | 解析 `traceparent` 后忽略 `parent_span_id`，生成孤儿根 Span | `1` | **KILLED** |
| `M1-03` | M1 | `error_span_marked_ok` | 异常路径仍将 Span 标记为 `ok` 且丢弃错误类型/消息 | `1` | **KILLED** |
| `M2-01` | M2 | `histogram_inf_bucket_broken` | 直方图 `+Inf` 桶漏计最后 1 个样本，破坏单调性与 `+Inf == _count` | `1` | **KILLED** |
| `M2-02` | M2 | `paid_gmv_metric_omitted_or_stale` | `tradewatch_paid_gmv_cents_total` 固定输出 `0` 不反映已支付金额 | `1` | **KILLED** |
| `M2-03` | M2 | `silent_drop_only_counts_errors` | 静默掉单指标仅统计 `error` Span 而不做已支付 vs 履约表对账 | `1` | **KILLED** |
| `M2-04` | M2 | `queue_backlog_hardcoded_zero` | 履约队列积压 gauge 固定返回 `0` | `1` | **KILLED** |
| `M3-01` | M3 | `log_drops_trace_id` | 结构化 JSON 日志丢失 `trace_id` 关联字段 | `1` | **KILLED** |
| `M3-02` | M3 | `phone_regex_misses_intl_hyphen` | 手机号脱敏正则漏掉 `+86`、空格与短横线变体 | `1` | **KILLED** |
| `M3-03` | M3 | `skip_nested_and_traceback_redaction` | 跳过异常 `traceback` 脱敏，泄露明文 PII | `1` | **KILLED** |
| `M4-01` | M4 | `payment_p99_threshold_disabled` | 支付 P99 延迟告警阈值放大 1000x 恒不触发 | `1` | **KILLED** |
| `M4-02` | M4 | `silent_drop_diluted_by_total_volume` | 提高静默掉单触发门槛导致单笔掉单被淹没 | `1` | **KILLED** |
| `M4-03` | M4 | `alert_missing_sample_trace_ids` | 告警载荷丢失关联故障订单的 `sample_trace_ids` | `1` | **KILLED** |
| `M4-04` | M4 | `over_sensitive_threshold_false_positive` | P99 阈值降为 `0.0ms` 导致正常健康基线误告警 | `1` | **KILLED** |

## 3. 变异测试捕获的判分改进记录

首轮变异测试结果为 `13/14`（`92.86%`）：变异体 `M2-03`（`silent_drop_only_counts_errors`）意外存活，原因是当时判分用例中同时存在 `2` 笔静默掉单和 `2` 条 DLQ `FulfillmentError` 异常 Span，数量巧合相等。

**修复措施**：在 `tests/test_outputs.py` 的 `test_m2_prometheus_metrics_dynamic_reconciliation_and_http_endpoint` 中新增中间态断言——在注入 `DROP1`、`DROP2` 之后、产生任何错误 Span 之前，直接校验 `tradewatch_silent_dropped_orders_total == 2` 且 `tradewatch_errors_total` 为空。重跑后杀死率提升至 **`14/14`（`100.0%`）**。
