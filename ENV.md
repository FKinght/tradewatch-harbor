# TradeWatch Harbor 运行环境与离线复现说明

## 1. 已验证宿主机与容器环境

| 组件 | 精确版本 |
| :--- | :--- |
| **Docker Engine** | `29.10.2`（Linux 容器引擎） |
| **基础镜像** | `python:3.11-slim@sha256:460ebf263e489b10d56154d7e3f4380623a3dbbb28c1c71d49a0a9766864801d`（已在 `Dockerfile` 固定摘要） |
| **容器内 Python** | `Python 3.11.18` |
| **运行时依赖** | **零第三方依赖**（纯 Python 3.11 标准库 + `sqlite3` WAL 模式 + `http.server`） |
| **测试依赖（全传递锁定）** | `pytest==8.3.5`, `iniconfig==2.3.1`, `packaging==26.4`, `pluggy==1.7.0` |
| **容器内完整 pip 清单** | `iniconfig==2.3.1`, `packaging==26.4`, `pip==24.0`, `pluggy==1.7.0`, `pytest==8.3.5`, `setuptools==79.0.1`, `wheel==0.46.3` |

## 2. 资源配置与离线运行约束（来自 `task.toml`）

- `allow_internet = false`（所有构建后运行均支持 `--network=none` 100% 离线复现）
- `cpus = 2`、`memory_mb = 2048`、`storage_mb = 4096`
- `build_timeout_sec = 300.0`、`verifier.timeout_sec = 180.0`、`agent.timeout_sec = 1800.0`

## 3. 标准复现命令

```bash
# 1. 构建镜像
docker build -t tradewatch-harbor ./environment

# 2. 空提交校验（基线 5/5 过，M1-M4 失败，退出码非 0）
docker run --rm --network=none \
  -v "$(pwd)/tests:/tests:ro" \
  tradewatch-harbor bash /tests/test.sh

# 3. 参考解校验（全部 20 测试与 check_m1..4 检查点 100% PASS，退出码 0）
docker run --rm --network=none \
  -v "$(pwd)/solution:/solution:ro" \
  -v "$(pwd)/tests:/tests:ro" \
  -v "$(pwd)/milestones:/milestones:ro" \
  tradewatch-harbor bash -c \
  "bash /solution/solve.sh && bash /tests/test.sh && python /milestones/checkpoints/check_m1.py && python /milestones/checkpoints/check_m2.py && python /milestones/checkpoints/check_m3.py && python /milestones/checkpoints/check_m4.py"

# 4. 14 语义变异体测试
python audit/run_mutation_test.py --image tradewatch-harbor --out audit/mutation_results.json

# 5. 4 类反作弊审计
python audit/run_anti_cheat_audit.py --image tradewatch-harbor --out audit/anti_cheat_results.json
```
