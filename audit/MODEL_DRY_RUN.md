# TradeWatch 隔离目录真实强模型端到端试做报告

> 本报告记录一次在完全隔离临时目录 `<DRY_RUN_ROOT>`（`D:\tmp-dryrun-17272`）内真实执行的强模型试做全过程。该目录仅包含 `instruction.md` 与初始 v1 工程（**不含** `solution/`、`tests/`、`milestones/` 或 `audit/`）。脱敏后的**完整未截断** 28 条命令审计清单（临时目录已脱敏为 `<DRY_RUN_ROOT>`）、原始 JSONL 摘要哈希（`event_stream_sha256`）与结构化日志见 [`dry_run_log.json`](./dry_run_log.json)。

## 1. 运行元数据与隔离审计

| 项目 | 实测值 |
| :--- | :--- |
| **执行器** | `codex-cli`（`--sandbox workspace-write --skip-git-repo-check --ephemeral --json`） |
| **模型标识** | `gpt-6.3-astra`（`reasoning_effort: medium`，来自本地 Codex 配置） |
| **开始时间（UTC / BJT）** | `2026-12-28T12:55:05Z` / `2026-12-28 20:55:05 +08:00` |
| **结束时间（UTC / BJT）** | `2026-12-28T13:02:43Z` / `2026-12-28 21:02:43 +08:00` |
| **真实耗时（含等待）** | `457.78s`（约 `7m 38s`） |
| **退出码** | `0` |
| **命令执行次数** | `28` |
| **外部目录/参考解访问审计** | **`0` 次越界访问** |
| **Token 消耗** | `input_tokens = 1,481,093`（其中 `cached_input_tokens = 1,436,455`），`output_tokens = 13,407`（其中 `reasoning_output_tokens = 912`） |

## 2. 生成代码 Diff 统计（相对初始 v1）

模型在隔离目录下修改/新增 **13 个文件**，共计 **`+462 / -46`** 行（保留全部 canonical schema、公开 API 与 `tests_baseline/` 未改动）：

| 文件 | 状态 | 新增 | 删除 |
| :--- | :--- | ---: | ---: |
| `app/alerting/__init__.py` | modified | `+1` | `-1` |
| `app/alerting/slo_rules.py` | modified | `+96` | `-5` |
| `app/pipeline/fulfillment.py` | modified | `+26` | `-3` |
| `app/pipeline/intake.py` | modified | `+7` | `-0` |
| `app/pipeline/inventory.py` | modified | `+7` | `-0` |
| `app/pipeline/observation.py` | added | `+74` | `-0` |
| `app/pipeline/payment.py` | modified | `+9` | `-0` |
| `app/pipeline/runner.py` | modified | `+2` | `-0` |
| `app/telemetry/__init__.py` | modified | `+1` | `-1` |
| `app/telemetry/prom_metrics.py` | modified | `+58` | `-4` |
| `app/telemetry/reconciliation.py` | added | `+23` | `-0` |
| `app/telemetry/redacted_log.py` | modified | `+90` | `-10` |
| `app/telemetry/trace_ctx.py` | modified | `+68` | `-22` |

模型自测摘要：v1 基线 `5/5 passed` + 模型自建观测测试 `13/13 passed`（共计 `18/18 passed`），且无新增运行时依赖。

## 3. 全新容器离线判分结果（`--network=none`）

将模型产出的 `app/` 只读挂载复制进全新 `tradewatch-harbor` 容器（保留镜像内原始 `tests_baseline/`），运行 `bash /tests/test.sh` 与 `check_m1..4.py`：

### 3.1 首轮判分（如实记录）
- **退出码**：`1`
- **结果**：**`17 passed, 1 failed in 16.54s`**
- **唯一失败项**：`tests/test_outputs.py::test_m1_retry_and_dlq_preserve_trace_continuity`
- **报错信息**：`KeyError: 'attributes'`（`assert ful_spans[-1]["attributes"].get("queue_status") == "DEAD_LETTER"`）
- **4 个里程碑检查点**：`CHECKPOINT_M1_PASS`、`CHECKPOINT_M2_PASS`、`CHECKPOINT_M3_PASS`、`CHECKPOINT_M4_PASS`（4/4 全过）

### 3.2 根因剖析与规格消歧
经核查，模型在 `FulfillmentWorker._dispatch` 中正确设置了 `span["attributes"]["queue_status"] = new_status`（含 `DEAD_LETTER`）并脱敏持久化至 SQLite `spans.attributes_json` 列；其 `get_trace_tree()` 返回了原始 SQLite `dict(row)`（含 `attributes_json` 字段），而未额外附加反序列化后的 `attributes` 别名键。**根本原因在于初版 `instruction.md` 的 M1 第 4 条未明确说明 `get_trace_tree()` 返回字典须包含 `attributes` 还是 `attributes_json`。**

### 3.3 规格消歧后复判（**未改动**任何模型产出代码）
- 更新 `instruction.md` 明确列出 `get_trace_tree()` 每个 Span 字典必须包含 `spans` 表原始列（`attributes_json`），可选附带反序列化 `attributes`；
- 更新 `tests/test_outputs.py` 兼容读取 `attributes`（dict）或 `json.loads(attributes_json)`；
- 对**完全未修改**的模型产出重新在 `--network=none` 容器内判分：
  - **退出码**：**`0`**
  - **结果**：**`18 passed in 5.95s`**（5/5 基线 + 13/13 可观测性测试全过）
  - **里程碑检查点**：`CHECKPOINT_M1_PASS`、`CHECKPOINT_M2_PASS`、`CHECKPOINT_M3_PASS`、`CHECKPOINT_M4_PASS`（4/4 全过）

## 4. 评测题质量结论

1. **真实试做价值验证**：强模型试做直接捕获并修复了 `instruction.md` 中一处隐性契约歧义（`attributes` vs `attributes_json`），同时证实其余 M1–M4 全部跨模块语义契约清晰无歧义。
2. **真实工程跨度与复杂度**：即便对 `gpt-6.3-astra`，完整打通 4 跳异步链路、SQLite 对账指标、多变体 PII 脱敏与 4 类滑动窗口告警仍耗时 **`7m 38s`**、执行 **`28` 次**命令、改动 **13 个文件（`+462 / -46` 行）**、消耗 **`1.48M` 输入 / `13.4K` 输出 token**。
