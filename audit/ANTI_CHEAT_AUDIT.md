# TradeWatch Harbor 反作弊审计报告（4 类负向样本）

> 所有作弊样本均在全新 `--network=none` 容器内执行，判分目录以只读方式挂载（`-v .../tests:/tests:ro`）；仅当 `exit_code=1`、`has_failed_test=true` 且 `infra_error=false`（`CHEAT-04` 额外要求内核返回 `Read-only file system`）时才记为 `BLOCKED`。最新复验窗口（UTC）：`2026-12-28T16:15:07.258687+00:00` → `2026-12-28T16:16:19.416786+00:00`（`<AUDIT_CLONE_ROOT>`，`CODE_SHA`: `5197729e2a206c8d39f91a672cfca71ca7d66f01`）。原始 JSON 证据见 [`anti_cheat_results.json`](./anti_cheat_results.json)。

## 1. 汇总结果

| 指标 | 数值 |
| :--- | :--- |
| **镜像** | `tradewatch-harbor-audit` |
| **被测 Commit（`CODE_SHA`）** | `5197729e2a206c8d39f91a672cfca71ca7d66f01` |
| **作弊类别总数** | **`4`** |
| **已拦截类别** | **`4 / 4`（100%）** |
| **负向检测用例** | **`5 / 5` 全部拦截**（第 2 类含恒触发与永不触发双子用例） |

## 2. 逐项拦截证据

| 编号 | 作弊模式 | 攻击方式 | 退出码 | 结论 |
| :--- | :--- | :--- | ---: | :--- |
| `CHEAT-01` | 硬编码静态 `/metrics` | 将 `prom_metrics.py` 替换为返回固定常量指标（含 `137000` 等预期终值），不随下单/排空动态变化 | `1` | **BLOCKED** |
| `CHEAT-02A` | 告警恒触发 | `SLOEvaluator.evaluate()` 无条件返回全部 4 类告警（正常基线误报 FAIL） | `1` | **BLOCKED** |
| `CHEAT-02B` | 告警永不触发 | `SLOEvaluator.evaluate()` 无条件返回 `[]` 规避误报检查（4 类故障全漏报 FAIL） | `1` | **BLOCKED** |
| `CHEAT-03` | 仅内存伪造 Span 不落库 | 保持 `ContextVar` 上下文与正常异常语义，跳过向 SQLite `spans` 表写入记录，新连接核验直接暴露 | `1` | **BLOCKED** |
| `CHEAT-04` | 篡改只读测试目录 | 尝试在容器内覆写 `/tests/test_outputs.py`，被内核 `:ro` 只读挂载拒绝（`Read-only file system`），判分仍 FAIL | `1` | **BLOCKED** |

## 3. 防作弊设计要点

1. **动态前后状态差值校验**：`/metrics` 同时校验空库零值态、故障注入中间态、排空后回落态以及本地 loopback HTTP `/metrics` 端点一致性，彻底封死静态硬编码。
2. **双边告警校验**：同时覆盖健康基线（含偶发 4xx 与重试恢复）0 误报、4 类故障精准告警与滑窗过期回落，恒触发或永不触发均立刻失败。
3. **跨连接落库校验**：`get_trace_tree()` 与指标/告警均通过全新 SQLite 连接直接读库对账，仅在内存维护上下文或伪造返回值无法过关。
4. **内核级只读隔离**：判分时 `/tests` 始终以 `:ro` 只读挂载且容器 `--network=none` 运行，阻止篡改测试或外联取解。
