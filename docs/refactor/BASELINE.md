# Spark 重构基线（自动生成）

> 生成时间：2026-12-02 19:21:44；机器：Linux-6.12.41+deb13-amd64-x86_64-with-glibc2.41 / 2 核 / 3921 MB

## 启动成本

| 指标 | 数值 |
|---|---|
| `import spark.web`（3 次取最小） | 9.01 s |
| `import spark`（3 次取最小） | 0.11 s |

## 规模

| 指标 | 数值 |
|---|---|
| Python 文件 | 190 |
| Python 行数 | 66,310 |
| 运行时依赖 | 28 |
| 测试用例（collect） | 1892 |
| 测试收集耗时 | 24 s |
| 跨包依赖边 | 374 |
| 循环依赖组（>1 模块） | 5 |

## 最大文件 top 10

| 行数 | 文件 |
|---:|---|
| 3858 | `src/spark/cli.py` |
| 2185 | `src/spark/tools/browser.py` |
| 1934 | `src/spark/store.py` |
| 1682 | `src/spark/web/state.py` |
| 1374 | `src/spark/tools/registry.py` |
| 1330 | `src/spark/config.py` |
| 1263 | `src/spark/plugins.py` |
| 1222 | `src/spark/control/app.py` |
| 1159 | `src/spark/web/routes.py` |
| 1059 | `src/spark/web/_handlers_settings.py` |

## 循环依赖组

- 8 模块：`spark.web._handlers`, `spark.web._handlers_chat`, `spark.web.remote_access`, `spark.web.remote_api`, `spark.web.routes`, `spark.web.server`, `spark.web.session_stream`, `spark.web.state`
- 3 模块：`spark.config`, `spark.platform_compat`, `spark.proc`
- 3 模块：`spark.core.graph`, `spark.core.loop`, `spark.core.subagent_runner`
- 2 模块：`spark.tools`, `spark.tools.registry`
- 2 模块：`spark.agents`, `spark.opencode_compat`

## 复现

```bash
PYTHONPATH=src python scripts/baseline_report.py
```
