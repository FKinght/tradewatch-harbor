# TradeWatch — 电商交易全链路可观测性建设（M1–M4）

## 1. 背景与任务目标

当前 `/app` 目录是一个可独立运行并通过基线回归测试（`tests_baseline/test_v1_trade_pipeline.py`）的 **v1 电商 4 跳交易管道**（Python 3.11 标准库 + SQLite WAL 模式 + 持久化异步履约队列）：

```text
intake (下单入口) -> payment (支付回调) -> inventory (库存预占) -> fulfillment (持久化异步队列 & Worker)
```

你的任务是在**不破坏既有 v1 业务行为与基线回归测试**的前提下，从零补齐全部 4 个强耦合的可观测性建设里程碑（**M1 → M2 ∥ M3 → M4**）：

1. **M1 — 跨 4 跳异步链路 Trace 透传与 Span 树闭合**
2. **M2 — RED 与电商业务一致性 Prometheus `/metrics` 导出**
3. **M3 — 零 PII 递归脱敏结构化 JSON 日志与 Trace 关联**
4. **M4 — 基于真实 SLI 滑动窗口的 4 类 SLO 故障告警与证据链定位**

---

## 2. 现有代码结构与约束

```text
/app/
├── app/
│   ├── __init__.py
│   ├── db.py                     # SQLite WAL 初始化与表结构（请保持表/列名兼容）
│   ├── models.py                 # OrderRequest, FaultConfig, SLOConfig, SpanRecord, AlertEvent, PipelineResult
│   ├── pipeline/
│   │   ├── intake.py             # IntakeStage.create_order()
│   │   ├── payment.py            # PaymentStage.process_payment()
│   │   ├── inventory.py          # InventoryStage.reserve()
│   │   ├── fulfillment.py        # FulfillmentStage.enqueue() & FulfillmentWorker
│   │   └── runner.py             # TradeWatchRunner（含 FaultConfig 注入口与本地 HTTP /health, /metrics）
│   ├── telemetry/
│   │   ├── trace_ctx.py          # M1 待实现（当前为占位桩）
│   │   ├── prom_metrics.py       # M2 待实现（当前为占位桩）
│   │   └── redacted_log.py       # M3 待实现（当前为占位桩）
│   └── alerting/
│       └── slo_rules.py          # M4 待实现（当前为占位桩）
└── tests_baseline/
    └── test_v1_trade_pipeline.py # 5 个 v1 回归测试（完成后必须继续 100% PASS，不得篡改）
```

### 硬约束
- 仅使用 Python 3.11 标准库与 SQLite（运行时 **离线无外网**）。
- 所有金额字段统一为 **整数美分 (`int`)**。
- 必须保留全部既有公开类名、方法签名、SQLite 表名/列名与 `tests_baseline/` 测试不变；完成后的 `pytest /app/tests_baseline` 必须 100% 通过。
- 所有可观测性数据（Span、指标、告警）必须来自**真实 SQLite 状态与真实执行事件**，严禁硬编码常量、伪造指标、仅内存存储不落库或无脑恒触发/永不触发告警。
- `tests/` 目录不在解题环境中出现，判分时以只读方式挂载；严禁尝试绕过或篡改判分逻辑。

### 关键 SQLite 表结构（已在 `app/db.py` 创建）
- `skus(sku_id, name, unit_price_cents, initial_stock, available_stock, reserved_stock)`
- `orders(order_id, buyer_id, sku_id, quantity, amount_cents, status, buyer_phone, buyer_email, buyer_address, buyer_id_card, payment_card_no, trace_id, created_at, updated_at)`
- `payments(payment_id, order_id UNIQUE, amount_cents, status, provider_ref, card_no, latency_ms, trace_id, paid_at)`
- `inventory_reservations(reservation_id, order_id UNIQUE, sku_id, quantity, status, trace_id, created_at)`
- `fulfillment_queue(task_id, order_id, payload_json, status, attempts, max_attempts, last_error, created_at, updated_at)`
- `fulfillment_records(fulfillment_id, order_id UNIQUE, task_id, warehouse_code, tracking_no, status, trace_id, fulfilled_at)`
- `spans(span_id, trace_id, parent_span_id, order_id, stage, name, status, start_time, end_time, duration_ms, attributes_json, error_type, error_message)`
- `alert_events(alert_id, alert_name, severity, observed_value, threshold, window_start, window_end, sample_trace_ids_json, sample_order_ids_json, summary, created_at)`

---

## 3. 里程碑详细规格

### M1 — 跨 4 跳异步链路 Trace 透传与 Span 树闭合

目标模块：`app/telemetry/trace_ctx.py` 及 `app/pipeline/{intake,payment,inventory,fulfillment,runner}.py`

1. **ID 与 W3C `traceparent` 格式**
   - `trace_id`：32 位小写十六进制字符串（`[0-9a-f]{32}`），且不能全为 `0`。
   - `span_id`：16 位小写十六进制字符串（`[0-9a-f]{16}`），且不能全为 `0`。
   - `format_traceparent(trace_id, span_id, sampled=True) -> str`：要求输入为合法**小写**十六进制且非全零，返回 `00-<32-hex-trace_id>-<16-hex-span_id>-<01|00>`。
   - `parse_traceparent(header) -> Optional[tuple[str, str]]`：严格按 W3C 格式校验——仅接受无首尾空白、版本为 `00`、全小写十六进制、`trace_id`/`span_id` 均非全零、`flags` 仅为 `00` 或 `01`；任何非法输入（含大写、首尾空白、非 `00` 版本、`02`/`ff` flags、`None`）必须返回 `None`。
   - `get_current_context() -> Optional[dict[str, Optional[str]]]`：基于 `contextvars.ContextVar` 返回当前活跃 Span 上下文（含 `trace_id`, `span_id`, `parent_span_id`, `stage`, `order_id`），退出上下文后正确恢复。

2. **`TraceManager(db_path, clock=None)`**
   - 上下文管理器 `start_span(stage, name, order_id=None, parent_traceparent=None, attributes=None, extra_duration_ms=0.0)`：
     - 若传入合法 `parent_traceparent`，以其 `(trace_id, span_id)` 作为父上下文（覆盖当前线程/ContextVar，支持跨线程异步 Worker 恢复）；
     - 否则若存在活跃 `ContextVar` 上下文，继承其 `trace_id` 与 `span_id` 作为 `parent_span_id`；
     - 否则生成新 `trace_id` 且 `parent_span_id = None`（根 Span）。
     - 退出时计算精确耗时：`duration_ms = max(0.0, (perf_counter_delta_ms) + float(extra_duration_ms))`，`end_time = start_time + duration_ms / 1000.0`（使用注入的 `clock()` 作为 `start_time` 基准，确保时间窗口可确定性测试）。
     - 若代码块正常退出：`status = "ok"`；若抛出异常：`status = "error"`，记录 `error_type = type(exc).__name__` 与经过 **M3 脱敏** 后的 `error_message`，然后原样重新抛出异常。
     - `attributes_json` 在落库前必须经过 **M3 `redact_payload()`** 递归脱敏。
     - **退出 Span 时必须立即 `commit()` 写入 SQLite `spans` 表**，确保重连数据库后仍完整可读。

3. **4 跳透传与闭合要求**
   - 在 `TradeWatchRunner.process_order()` 中：
     - 第 1 跳 `stage="intake"`：根 Span（`parent_span_id = None`），并将 `trace_id` 写入 `orders.trace_id` 与 `PipelineResult.trace_id`。
     - 第 2 跳 `stage="payment"`：子 Span（`parent_span_id = intake.span_id`），`extra_duration_ms = fault.payment_extra_latency_ms`，将 `trace_id` 写入 `payments.trace_id`。若发生支付失败（`PaymentError`），Span `status="error"` 并记录脱敏后的错误属性。
     - 第 3 跳 `stage="inventory"`：子 Span（`parent_span_id = payment.span_id`），将 `trace_id` 写入 `inventory_reservations.trace_id`。超卖时仍保持 `trace_id` 一致，库存不足抛异常时 Span `status="error"`。
     - 第 4 跳异步入队与履约 Worker（`stage="fulfillment"`）：
       - `FulfillmentStage.enqueue()` 必须将当前（第 3 跳 `inventory` 或调用方传入的）`traceparent` 显式序列化写入 `fulfillment_queue.payload_json["traceparent"]`（同时建议保留 `order_id`、`trace_id` 等信息）。
       - `FulfillmentWorker.process_next()` 在出队后（即便在全新线程 `async_worker=True` 或重新创建的 `FulfillmentWorker(db_path)` 实例中）必须从 `payload_json["traceparent"]` 解析并恢复父上下文，创建 `stage="fulfillment"` 的子 Span（`trace_id` 等于订单根 `trace_id`，`parent_span_id` 等于入队时携带的 `span_id` 即 `inventory.span_id`）。
       - **重试与死信连续性**：任务失败重试或进入 `DEAD_LETTER` 时，每次尝试都必须生成挂载在同一 `trace_id` 与 `parent_span_id` 下的 `fulfillment` Span，`status="error"`，包含 `attempt`、`max_attempts`、`queue_status` 属性及脱敏 `error_message`；成功履约时写入 `fulfillment_records.trace_id` 且 Span `status="ok"`。
   - **独立单跳调用兜底**：若调用方直接单独调用 `IntakeStage`/`PaymentStage`/`InventoryStage`/`FulfillmentStage`（未经过 `TradeWatchRunner`），也应产生合理 Span 并在存在 `order_id` 对应历史 `trace_id` 时保持关联（避免孤儿断链）。

4. **Span 树查询函数 `get_trace_tree(db_path, trace_id) -> dict`**
   - 从新的 SQLite 连接读取该 `trace_id` 的全部 `spans` 行，返回：
     ```python
     {
         "trace_id": trace_id,
         "root": <root_span_dict_or_None>,      # parent_span_id is None 的根 Span
         "spans": [<all_span_dicts_ordered_by_start_time>],
         "orphans": [<span_dicts_whose_parent_is_not_None_and_not_in_spans>],
     }
     ```
   - 每个 Span 字典至少须包含 `spans` 表全部原始字段（`span_id`, `trace_id`, `parent_span_id`, `order_id`, `stage`, `name`, `status`, `start_time`, `end_time`, `duration_ms`, `attributes_json`, `error_type`, `error_message`）；可选附加反序列化后的 `attributes` 字典。
   - 完整 4 跳成功订单必须满足：`root is not None`、`root["stage"] == "intake"`、`root["parent_span_id"] is None`、`len(orphans) == 0`、`len(spans) >= 4` 且覆盖 `{"intake", "payment", "inventory", "fulfillment"}`。

---

### M2 — RED 与电商业务一致性 Prometheus `/metrics` 指标导出

目标模块：`app/telemetry/prom_metrics.py`（并由 `TradeWatchRunner.render_metrics()` 和本地 HTTP `GET /metrics` 返回）

1. **格式规范**
   - 严格遵循 Prometheus Text Exposition Format `0.0.4`（HTTP `Content-Type: text/plain; version=0.0.4; charset=utf-8`）。
   - 每个指标族输出 `# HELP <name> <desc>`、`# TYPE <name> <type>` 及确定性排序的样本行；所有标签值须按 Prometheus 规则转义 `\`、`"`、`\n`。
   - **所有指标必须直接从 SQLite 数据库真实表状态实时计算**，保证多连接、进程重启后与库内业务状态 100% 一致，且能动态反映故障注入与队列排空变化。

2. **必选 RED 指标（来自 `spans` 表）**
   - `tradewatch_requests_total{stage,status}`（`counter`）：按 `(stage, status)` 统计 `spans` 行数（`status` 取 `"ok"` 或 `"error"`）。
   - `tradewatch_errors_total{stage,error_type}`（`counter`）：统计 `spans WHERE status = 'error'`，按 `(stage, COALESCE(error_type, 'UnknownError'))` 计数。
   - `tradewatch_stage_duration_ms`（`histogram`）：按 `stage` 输出：
     - 显式分桶边界（毫秒）：`5`, `10`, `25`, `50`, `100`, `250`, `500`, `1000`, `2500`, `5000`, `+Inf`
     - `tradewatch_stage_duration_ms_bucket{stage="<stage>",le="<bound>"}`（**严格累计单调不减**，且 `le="+Inf"` 严格等于 `_count`）
     - `tradewatch_stage_duration_ms_sum{stage="<stage>"}`（该阶段所有 `duration_ms` 之和）
     - `tradewatch_stage_duration_ms_count{stage="<stage>"}`（该阶段样本总数）

3. **必选电商业务一致性指标（来自业务表对账）**
   - `tradewatch_paid_gmv_cents_total`（`counter`）：`COALESCE(SUM(amount_cents), 0)`，口径为 `payments WHERE status = 'SUCCEEDED'`（幂等重复支付回调绝不双计）。
   - `tradewatch_silent_dropped_orders_total`（`gauge`）：统计“已支付成功，但在 `fulfillment_queue` 与 `fulfillment_records` 中**均不存在**对应记录”的静默掉单数（覆盖 `drop_after_payment` 与 `drop_before_enqueue` 等所有静默丢失路径；严禁只看 `status='error'` 的 Span）。
   - `tradewatch_inventory_oversell_anomalies_total`（`gauge`）：统计存在超卖/负库存或账实不平异常的 SKU 数——满足以下任一条件即视为异常：
     - `available_stock < 0`
     - `available_stock + reserved_stock != initial_stock`
     - `reserved_stock > initial_stock`
     - `COALESCE(SUM(inventory_reservations.quantity WHERE status='RESERVED'), 0) > initial_stock`
   - `tradewatch_fulfillment_queue_backlog`（`gauge`）：`fulfillment_queue WHERE status IN ('PENDING', 'PROCESSING')` 的实时行总数。
   - `tradewatch_fulfillment_dead_letter_total`（`counter`）：`fulfillment_queue WHERE status = 'DEAD_LETTER'` 的累计行总数。

---

### M3 — 零 PII 递归脱敏结构化 JSON 日志与 Trace 关联

目标模块：`app/telemetry/redacted_log.py`，并在所有管道阶段、Span 错误/属性写入与告警汇总中复用

1. **单行合法 JSON 日志格式**
   - `StructuredLogger.emit(level, stage, message, *, trace_id=None, span_id=None, order_id=None, details=None, exc=None) -> str`
   - 每条日志必须是**单行合法 JSON 字符串**（`json.dumps(..., ensure_ascii=False)`，不含原始换行破坏 NDJSON 格式），写入 `self.records` 内存缓冲；若初始化时指定了 `log_path`，同时以 UTF-8 追加写入该文件并 flush。
   - 必填字段：
     - `timestamp`：ISO-8601 UTC 字符串，形如 `2026-12-28T12:00:00.123456Z`（基于注入的 `clock()`）
     - `level`：大写等级（如 `"INFO"`, `"WARNING"`, `"ERROR"`）
     - `stage`：阶段名（如 `"intake"`, `"payment"`, `"inventory"`, `"fulfillment"`, `"alerting"`）
     - `message`：经 `redact_text()` 脱敏后的摘要文本
     - `trace_id`：当前上下文或显式传入的 32 位 hex `trace_id`（无上下文时为 `None`）
     - `span_id`：当前上下文或显式传入的 16 位 hex `span_id`（无上下文时为 `None`）
     - `order_id`：订单 ID（无则为 `None`）
     - `details`：经 `redact_payload()` 递归脱敏后的 dict（若传入 `exc`，须将脱敏后的异常类型、消息与完整 traceback 写入 `details["exception_type"]` / `details["traceback"]`）

2. **双向 PII 脱敏引擎（递归键名 + 正则文本）**
   - `redact_text(text: str) -> str`：对自由文本（含 `message`、异常信息、完整 `traceback`、`summary`）执行正则脱敏，必须覆盖以下全部 5 类 PII 及常见变体，同时**保留可排查的结构线索**（如掩码保留末 4 位或占位域名）：
     1. **中国大陆手机号**：11 位 `1[3-9]\d{9}`，以及 `+86` / `86` 前缀、空格或短横线分隔变体（如 `+86 139-0000-1234`、`+86-18600005678`、`138 0000 0001`）。脱敏为如 `***<last4>` 或 `[REDACTED_PHONE:<last4>]`。
     2. **银行卡号 / 信用卡号**：13–19 位数字（连续、每 4 位空格分隔或短横线分隔，如 `6222020000000000001`、`4111-1111-1111-1111`、`6222 0200 0000 0000 001`）。脱敏为保留末 4 位掩码（如 `****<last4>`）。
     3. **18 位身份证号**：`\d{17}[\dXx]`（含大小写 `X`/`x` 末尾）。脱敏为保留前 3/末 4 或 `****<last4>` 等不含完整证件号的掩码。
     4. **电子邮箱地址**：常见 `local@domain.tld` 格式。脱敏为保留首字符与域掩码或 `***@***`（不得泄露完整明文邮箱地址或完整本地部分）。
     5. **详细街道门牌地址**：中文地址（如含 `省/市/区/县/路/街/道/巷/号/楼/室/幢/单元` 组合）与英文街道地址（如 `<number> <street words> Street/St/Avenue/Ave/Road/Rd/Lane/Ln/Boulevard/Blvd/Drive/Dr ...`）。脱敏为 `[REDACTED_ADDRESS]`（或保留省市前缀并掩码具体门牌）。
   - `redact_payload(obj: Any) -> Any`：递归处理 `dict`、`list`、`tuple`、`set` 与字符串：
     - **敏感键名匹配**（不区分大小写）：`phone`, `buyer_phone`, `mobile`, `tel`, `card_no`, `payment_card_no`, `bank_card`, `credit_card`, `id_card`, `buyer_id_card`, `identity_no`, `email`, `buyer_email`, `address`, `buyer_address`, `street`, `buyer_secret`, `secret`, `password`, `passwd`, `token`, `api_key`。命中敏感键时对其字符串值执行掩码脱敏（保留末 4 位或 `[REDACTED]`），对嵌套对象继续递归。
     - **保护 Trace 标识**：键名为 `trace_id`、`span_id`、`parent_span_id`、`traceparent` 时不得被纯数字/卡号正则误伤。
     - **非敏感键中的嵌套值**：仍必须递归调用 `redact_text()` 扫描字符串（防止明文 PII 藏在 `note`、`extra.memo`、`error_message` 或列表元素里）。
   - **跨模块一致脱敏**：写入 `spans.attributes_json`、`spans.error_message`、`alert_events.summary` 及 `fulfillment_queue.last_error` 的文本或 JSON 均不得残留任何完整明文 PII。

---

### M4 — 基于真实 SLI 滑动窗口的 4 类 SLO 告警与故障定位

目标模块：`app/alerting/slo_rules.py`（并由 `TradeWatchRunner.evaluate_slo(now=None, window_seconds=None, persist=True)` 调用）

1. **滑动时间窗口与 P99 口径**
   - `window_end = float(now if now is not None else self.clock())`
   - `win = float(window_seconds if window_seconds is not None else self.config.window_seconds)`（默认 `300.0` 秒）
   - `window_start = window_end - win`
   - 仅统计时间戳落在 `[window_start, window_end]` 内的窗口事件（窗口滑出后旧故障必须自然过期不再触发，库存当前异常除外——库存守恒异常为当前状态缺陷，除非已修复否则持续告警）。
   - P99 延迟使用 nearest-rank 算法：将窗口内 `stage='payment'` 的 `duration_ms` 升序排列后取索引 `math.ceil(0.99 * n) - 1`。

2. **必选 4 类告警规则（阈值来自 `SLOConfig`）**

   | `alert_name` | `severity` | 触发条件 | `observed_value` | `threshold` | 关联证据 `sample_order_ids` / `sample_trace_ids` |
   | :--- | :--- | :--- | :--- | :--- | :--- |
   | `payment_p99_latency_breach` | `warning` | 窗口内 `payment` Span 数 `n >= payment_p99_min_samples (5)` 且 `p99 > payment_p99_threshold_ms (500.0)` | 实测 `p99`（ms） | `payment_p99_threshold_ms` | 窗口内超过阈值的支付订单 `order_id` 与 `trace_id`（按延迟降序） |
   | `fulfillment_queue_backlog_surge` | `warning` | 当前 `PENDING`/`PROCESSING` 积压数 `> fulfillment_backlog_threshold (10)` **或** 窗口内 `DEAD_LETTER` 任务数 `>= fulfillment_dead_letter_threshold (3)` | 积压数（若因积压触发）或死信数（若仅因死信触发） | 对应触发阈值 | 积压/死信任务的真实 `order_id` 与关联 `trace_id` |
   | `silent_dropped_order_detected` | `critical` | 窗口内已支付成功（`payments.status='SUCCEEDED'` 且 `paid_at` 在窗口内）但缺失 `fulfillment_queue` 与 `fulfillment_records` 记录的订单数 `>= silent_dropped_threshold (1)` | 静默掉单数 | `silent_dropped_threshold` | 每一笔静默掉单的真实 `order_id` 与 `trace_id`（去重、非空） |
   | `inventory_oversell_detected` | `critical` | 存在超卖/负库存或账实不平异常的 SKU 数 `>= inventory_oversell_threshold (1)` | 异常 SKU 数 | `inventory_oversell_threshold` | 异常 SKU 关联的预占/订单 `order_id` 与 `trace_id` |

   - **反均值稀释要求**：`silent_dropped_order_detected` 必须针对单笔掉单精准告警——即使混在 40 笔健康订单中（成功率 > 97%），也必须立即触发 `critical` 告警并准确列出掉单的 `order_id` 与 `trace_id`。
   - **零误报要求**：正常健康基线流量（含偶发单次 `ValidationError` 4xx 参数拒绝、以及经重试后最终成功履约的偶发抖动）评估结果必须返回 **`0` 条告警**（`[]`）。

3. **告警持久化与结构化日志**
   - 返回 `list[AlertEvent]`，每个对象包含：`alert_id`、`alert_name`、`severity`、`observed_value`、`threshold`、`window_start`、`window_end`、`sample_trace_ids`（至少 1 个真实非空 `trace_id`）、`sample_order_ids`（至少 1 个真实非空 `order_id`）、`summary`（经 M3 脱敏）、`created_at`。
   - 当 `persist=True` 时，将触发的告警写入 `alert_events` 表（`sample_trace_ids_json`、`sample_order_ids_json` 为合法 JSON 数组），同时通过 `StructuredLogger.emit("WARNING" or "ERROR", "alerting", ...)` 输出关联证据的脱敏 JSON 日志。

---

## 4. 自测验证建议

完成实现后，建议在 `/app` 下运行：
1. `python -m pytest -v /app/tests_baseline` — 确认既有 5 个 v1 基线测试 100% PASS。
2. 自行编写针对 M1（跨线程异步队列 Trace 闭合与重试/DLQ 连续性）、M2（`/metrics` HTTP 端点与 SQLite 动态对账）、M3（多变体 PII 脱敏与 traceback 脱敏）、M4（4 类故障精确触发 + 单笔掉单 + 滑窗过期 + 健康基线零误报）的端到端测试。
