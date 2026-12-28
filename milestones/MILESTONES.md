# TradeWatch 里程碑拆解与依赖说明（M1–M4）

## 1. 里程碑依赖总览

- **M1（基础依赖）**：跨 4 跳异步队列的 W3C `traceparent` 透传与 SQLite Span 树闭合。
- **M2（与 M3 可并行，依赖 M1）**：基于 `spans` 表与真实业务表对账的 Prometheus `/metrics` RED + 电商一致性指标。
- **M3（与 M2 可并行，双向耦合 M1）**：递归键名 + 正则双向 PII 脱敏结构化 JSON 日志，同时为 M1 的 `spans.attributes_json`/`error_message` 提供统一脱敏保护。
- **M4（汇合阶段，依赖 M1 + M2 + M3）**：基于真实 SLI 滑动时间窗口的 4 类 SLO 告警，强绑定 M1 真实 `sample_trace_ids`、复用 M2 库存/掉单对账口径，并经 M3 输出脱敏告警汇总日志。

依赖图源码见 [`dependency_graph.mmd`](./dependency_graph.mmd)。

## 2. 各里程碑职责与检查点

| 里程碑 | 核心模块 | 关键契约与难点 | 检查点脚本 |
| :--- | :--- | :--- | :--- |
| **M1** | `app/telemetry/trace_ctx.py`、`app/pipeline/*` | W3C `traceparent` 显式序列化进 `fulfillment_queue.payload_json`；跨线程/重连数据库恢复父 Span；重试与死信归属同一 `trace_id`；零孤儿 Span。 | `checkpoints/check_m1.py` |
| **M2** | `app/telemetry/prom_metrics.py` | Prometheus `0.0.4` 输出（内存方法 + loopback HTTP `/metrics`）；Histogram 单调递增且 `+Inf == _count`；GMV/静默掉单/超卖/积压/死信全部从 SQLite 实时计算。 | `checkpoints/check_m2.py` |
| **M3** | `app/telemetry/redacted_log.py` | 单行 JSON 日志（含 `timestamp`/`level`/`stage`/`message`/`trace_id`/`span_id`/`order_id`/`details`）；覆盖手机号（含 `+86`/短横线）、13–19 位银行卡、18 位身份证、邮箱、中英文地址及异常 traceback 递归脱敏。 | `checkpoints/check_m3.py` |
| **M4** | `app/alerting/slo_rules.py` | 滑动窗口 P99 延迟、队列积压/死信、单笔静默掉单（反均值稀释）、库存超卖/守恒偏差 4 类告警；绑定真实 `sample_trace_ids` 与 `sample_order_ids`；健康基线 0 误告警。 | `checkpoints/check_m4.py` |

## 3. 执行与遥测记录

真实耗时、起止时间戳、命令执行数及 token 遥测记录见 [`execution_telemetry.json`](./execution_telemetry.json)。
