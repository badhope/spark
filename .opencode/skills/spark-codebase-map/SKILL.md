---
name: 代码地图
description: Spark 仓库的分层地图：改某个功能该去哪个目录、哪些文件是入口。用于开工前的定位，避免满仓库乱搜。
---

# 代码地图

## 入口

| 入口 | 文件 |
|---|---|
| HTTP 服务启动 | `src/spark/web/server.py`、`src/spark/cli.py` |
| 路由注册 | `src/spark/web/routes.py` |
| 聊天与 SSE | `src/spark/web/_handlers_chat.py` |
| Agent 主循环 | `src/spark/core/loop.py` |
| 工具注册 | `src/spark/tools/registry.py` |
| 工具实现 | `src/spark/tools/*.py`（browser 单独在 `tools/browser.py`） |
| 模型接入 | `src/spark/providers/`、`src/spark/relay.py` |
| 会话/消息存储 | `src/spark/store.py` |
| Web 运行时状态 | `src/spark/web/state.py` |
| 沙箱与进程 | `src/spark/sandbox.py`、`src/spark/pty/` |
| 审批策略 | `src/spark/policy.py`、`src/spark/web/_handlers_governance.py` |
| 多租户控制面 | `src/spark/control/`（独立 FastAPI，`/api/v1`） |
| 前端 | `web/src/`，构建产物 `src/spark/web/dist` |

## 按需求找位置

| 要改的东西 | 去哪 |
|---|---|
| 加一个工具 | `tools/` 新建模块 + 在 registry 注册 + 测试 |
| 加一个 API | `web/_handlers_*.py` + `routes.py` 注册 + `scripts/export_openapi.py` 快照 |
| 改模型调用/重试 | `providers/`、`relay.py` |
| 改会话数据结构 | `store.py` + 迁移 + `web/state.py` |
| 改审批行为 | `policy.py` + 审批 handler |
| 改前端页面 | `web/src/components|pages` |
| 改 CLI 命令 | `cli.py`（W1 后拆到 `transport/cli/commands/`） |

## 约定

- 改之前先读同目录的相邻实现，照现有模式写。
- 不跨层直接调用：HTTP handler 不直接操作 SQLite，工具不直接读配置全局单例。
- 新增文件前先确认目标上下文（见 `docs/refactor/02-模块化.md`）。
