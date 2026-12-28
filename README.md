# TradeWatch Harbor — 电商交易全链路可观测性建设基准

[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](./LICENSE)
[![Python 3.11](https://img.shields.io/badge/Python-3.11.18-green.svg)](./ENV.md)
[![Offline Harbor](https://img.shields.io/badge/Harbor-Offline%20%28--network%3Dnone%29-success.svg)](./task.toml)

**TradeWatch Harbor** 是一个 100% 原创的 B4 困难级 **Harbor** 可观测性建设评测环境。初始代码库是一套可独立运行并通过基线回归测试的 **v1 电商 4 跳异步交易管道**（`intake -> payment -> inventory -> fulfillment` + SQLite WAL 持久化队列），要求解题者在保持既有业务与 `tests_baseline/` 零回归的前提下，完成 4 个强耦合可观测性里程碑（**M1 → M2 ∥ M3 → M4**）。

## 架构与里程碑依赖图

```mermaid
flowchart TD
    V1["v1 Baseline (4-Hop Trade Pipeline)"] --> M1["M1: Trace Propagation & Span Tree (trace_ctx + pipeline)"]
    M1 --> M2["M2: Prometheus RED & Business Metrics (prom_metrics)"]
    M1 --> M3["M3: Zero-PII Structured JSON Logs (redacted_log)"]
    M3 -->|"Scrubbed span attributes & error_message"| M1
    M2 --> M4["M4: Sliding-Window SLO Alerting (slo_rules)"]
    M3 -->|"Redacted alert summaries & evidence logs"| M4
    M1 -->|"Real sample_trace_ids root-cause binding"| M4
    M4 --> VER["Verifier (tests/test_outputs.py + 14 Mutants + 4 Anti-Cheat)"]
```

- **M1 — 跨 4 跳异步链路 Trace 透传与 Span 树闭合**：W3C `traceparent` 写入异步履约队列载荷；跨线程与重连数据库恢复父 Span；异常重试与 `DEAD_LETTER` 全程保持 `trace_id` 连续且零孤儿 Span。
- **M2 — RED 与电商业务一致性 Prometheus `/metrics` 指标**：标准 `0.0.4` 文本格式（内存方法 + loopback HTTP `/metrics`）；`tradewatch_requests_total`、`tradewatch_errors_total`、`tradewatch_stage_duration_ms` 直方图以及基于 SQLite 实时对账的 GMV、静默掉单、库存超卖、队列积压与死信指标。
- **M3 — 零 PII 递归脱敏结构化 JSON 日志**：单行合法 JSON + Trace 关联；递归键名与正则双向脱敏覆盖手机号（含 `+86`/空格/短横线）、13–19 位银行卡、18 位身份证（`X`/`x`）、邮箱、中英文街道地址及异常 `traceback`，并同步保护 `spans` 与 `alert_events`。
- **M4 — 滑动窗口 SLI/SLO 告警与故障证据链定位**：精准检测 `payment_p99_latency_breach`、`fulfillment_queue_backlog_surge`、`silent_dropped_order_detected`（单笔掉单绝不被均值稀释）与 `inventory_oversell_detected`，强绑定真实 `sample_trace_ids`/`sample_order_ids`，健康基线 0 误告警。

## 实测验收摘要

| 验收维度 | 实测结果 | 证据文件 |
| :--- | :--- | :--- |
| **空提交校验** | 基线 5/5 过，M1–M4 失败（`7 passed, 13 failed`, exit `1`） | [`audit/VERIFICATION_REPORT.md`](./audit/VERIFICATION_REPORT.md) |
| **参考解判分** | **`20 / 20 passed`** + **`4 / 4`** 检查点全过（exit `0`） | [`audit/VERIFICATION_REPORT.md`](./audit/VERIFICATION_REPORT.md) |
| **变异测试** | **`14 / 14` KILLED（`100.0%`）**（严格语义断言判定；首轮 `13/14`，补强 `M2-03` 后达 `100%`） | [`audit/MUTATION_REPORT.md`](./audit/MUTATION_REPORT.md) |
| **反作弊审计** | **`4 / 4` 类（`5 / 5` 检测）全部 BLOCKED**（严格语义阻断判定） | [`audit/ANTI_CHEAT_AUDIT.md`](./audit/ANTI_CHEAT_AUDIT.md) |
| **隔离强模型试做** | `gpt-6.3-astra`（`457.78s`，`28` 命令，`0` 越界）：首轮 `17/18`，消歧 `attributes_json` 后未改代码 **`18/18` PASS** | [`audit/MODEL_DRY_RUN.md`](./audit/MODEL_DRY_RUN.md) |
| **来源与授权** | 100% 原创 + MIT 许可 + 显式授权 AI 训练/评测/改写 + 零真实 PII/凭证 | [`RIGHTS_AND_PROVENANCE.md`](./RIGHTS_AND_PROVENANCE.md) |

## 快速复现命令

```bash
docker build -t tradewatch-harbor ./environment

# 空提交（期望退出码非 0）
docker run --rm --network=none \
  -v "$(pwd)/tests:/tests:ro" \
  tradewatch-harbor bash /tests/test.sh

# 参考解 + 全部里程碑检查点（期望退出码 0，20/20 PASS）
docker run --rm --network=none \
  -v "$(pwd)/solution:/solution:ro" \
  -v "$(pwd)/tests:/tests:ro" \
  -v "$(pwd)/milestones:/milestones:ro" \
  tradewatch-harbor bash -c \
  "bash /solution/solve.sh && bash /tests/test.sh && python /milestones/checkpoints/check_m1.py && python /milestones/checkpoints/check_m2.py && python /milestones/checkpoints/check_m3.py && python /milestones/checkpoints/check_m4.py"

# 14 个语义变异体测试 & 4 类反作弊审计
python audit/run_mutation_test.py --image tradewatch-harbor --out audit/mutation_results.json
python audit/run_anti_cheat_audit.py --image tradewatch-harbor --out audit/anti_cheat_results.json
```

完整环境版本与离线说明见 [`ENV.md`](./ENV.md)，依赖许可清单见 [`LICENSES.md`](./LICENSES.md)，里程碑拆解见 [`milestones/MILESTONES.md`](./milestones/MILESTONES.md)。
