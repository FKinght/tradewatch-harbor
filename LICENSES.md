# 依赖与 SPDX 许可证清单

本仓库自身代码、测试、文档与审计产物均采用 **MIT License**（见 [`LICENSE`](./LICENSE)）。以下为容器构建与运行依赖的 SPDX 许可清单：

| 组件 / 包名 | 锁定版本 | 用途 | SPDX 许可证 |
| :--- | :--- | :--- | :--- |
| `python:3.11-slim` | `Python 3.11.18` | 基础运行镜像（CPython + Debian Slim） | `PSF-2.0`（CPython）；系统基础包见镜像内 `/usr/share/doc/*/copyright` |
| `sqlite3`（stdlib） | Python 内置 | 交易状态、持久化履约队列、Span 与告警存储（WAL 模式） | `blessing`（Public Domain） |
| `pytest` | `8.3.5` | 基线测试与 Harbor 独立判分测试框架 | `MIT` |
| `pluggy` | `1.7.0` | `pytest` 传递依赖 | `MIT` |
| `iniconfig` | `2.3.1` | `pytest` 传递依赖 | `MIT` |
| `packaging` | `26.4` | `pytest` 传递依赖 | `Apache-2.0 OR BSD-2-Clause` |
| `pip` | `24.0` | 构建期包管理器 | `MIT` |
| `setuptools` | `79.0.1` | 镜像内置构建工具 | `MIT` |
| `wheel` | `0.46.3` | 镜像内置 wheel 支持 | `MIT` |

> **零 Copyleft 污染声明**：TradeWatch 自身业务与测试依赖链不包含 GPL/AGPL 等强传染性许可证依赖。
