# 积木式重建顺序

> 目标：把现有 Spark 拆成可替换的层，从底层往上装回去。不是重写一个新项目，而是把现有代码里已经存在的零件，按正确边界重新接线。
> 每一块都必须能单独测试、单独回退、单独替换。

## 0. 当前状态（2026-12-03）

- 腾讯云 2C2G 已运行 Spark 1.4.0 容器（healthy），公网入口 `spark.badhope.top` 仍待 DNS；本次只做本地代码与架构，不把部署文件混入发布提交。
- 开发基线：`mvp/1.0` 分支；已删除 VSCode 扩展、死前端文件、Orval 生成链与 OpenAPI 快照、GitHub 自动流水线。
- 已保留：Python 66k 行、TS/TSX 24k 行、Go 947 行、190 个 Python 测试文件。
- 已删除：`vscode-spark/`（6 JS + VSIX + tests）、`MobileShell/BrowserModal/FileViewer/api.schema.ts`、`.github/workflows/`。
- 未完成：死代码之外的大文件拆分、FastAPI 收口、SQLAlchemy 收口、Go 切流、Rust 迁移。

## 1. 组装顺序总图

```text
Step 0  冻结当前可运行基线（本地）
Step 1  L0 契约：domain / ports / contracts
Step 2  L1 平台：config / paths / logging / secrets
Step 3  L2 存储：Repository + SQLAlchemy/Alembic + SQLite/Postgres
Step 4  L3 Agent：Runtime / TurnState / Context / Approval
Step 5  L4 执行：Tool ports + Rust 影子 + Go MCP
Step 6  L5 扩展：Skills / Plugins / Prompts / Hooks
Step 7  L6 运输：Go 边缘 + Python API + CLI/TUI + ACP
Step 8  L7 界面：对话优先 + 组件库 + i18n
Step 9  L8 控制面：复用 domain/ports，不复制
Step 10 L9 交付：本地构建、SBOM、许可证清单
```

## 2. Step 0：冻结基线

**目的：** 重建期间任何一步都能回到“可运行”的状态。

- 保留 `spark-dev` 源码包与当前分支；
- 本地跑通：`python -m pytest`（允许依赖缺失的定向集）、`npm run build`、`go test ./...`；
- 记录当前前端入口 JS gzip 体积、Python 启动 p50、Go 网关 p95；
- 不部署、不连服务器、不改线上。

**退出条件：** 一条命令能启动 Web；一条命令能跑核心测试；一条命令能构建前端。

## 3. Step 1：L0 契约

先做，不得跳过。

- 建 `src/spark/domain/`：Session、Turn、Message、Approval、ToolCall、Checkpoint、Lease、Device、Tenant；
- 建 `src/spark/ports/`：`LLM`、`Tool`、`Storage`、`ExecSandbox`、`EventSink`、`IndexService`；
- 建 `contracts/`：HTTP/SSE 事件、工具参数 JSON Schema、错误码；
- 每个 port 加 fake 实现与契约测试；
- 把 `web/api_spec.py` 的 OpenAPI 从“可选 FastAPI”变成真正的契约源；前端类型由它生成，不再手写第三套。

**退出条件：** 换一个 Storage/Exec 实现，业务代码不改；契约测试能在 Python 与 Go/Rust 之间复用。

## 4. Step 2：L1 平台

- `config.py` 拆为 `platform/config/{schema,sources,paths,validate}.py`；
- 密钥读取只有一条路径；日志/OTel 由 platform 注入；
- 删除循环依赖：config 不 import Agent/Web/Tools。

**退出条件：** `config` 单测通过；没有 `spark.core`/`spark.web` 反向 import。

## 5. Step 3：L2 存储

- `store.py` 按域拆：sessions / messages / checkpoints / queue / automations / billing；
- 所有 SQL 走 Repository；本地 SQLite 与平台 Postgres 共用同一套 schema；
- 迁移统一 Alembic；旧 v1-v8 只保留兼容读取；
- 会话/队列/租约/设备/配额/审计先迁；消息/检查点后迁，先双写。

**退出条件：** SQLite 与 Postgres 契约测试同过；迁移可升降级；旧数据可读。

## 6. Step 4：L3 Agent 运行时

- 抽 `AgentRuntime`、`TurnState`、`ContextBuilder`、`ApprovalGate`；
- `core/loop.py` 只做回合编排，不再直接拿 store/web 全局；
- `core/graph.py` 只产计划/状态，不反向 import transport；
- Provider 只做适配，路由/fallback 独立。

**退出条件：** 同一会话在 Python loop 与 LangGraph 路径行为一致；审批挂起/恢复测试通过。

## 7. Step 5：L4 执行

- `tools/registry.py` 拆 catalog/validation/policy；内置工具自注册；
- `sandbox.py` 抽 `ExecSandbox` port；Rust `spark-exec` 只做影子；
- `edit/` 抽 `PatchApplier` port；Rust 影子逐字节对比；
- `symbol_graph`/`semantic_index` 抽 `IndexService` port；Rust 影子先只读；
- `mcp_registry` 抽 `McpGateway`；Go `spark-mcpd` 候选；
- 浏览器保留 Playwright，不自造。

**退出条件：** Python 与 Rust/Go 影子输出等价；开关能一键切回 Python。

## 8. Step 6：L5 扩展

- Skills/插件/命令/提示词都有 manifest、版本、权限；
- 插件工具独立进程；hook 不阻塞主循环；
- 知识库/记忆索引归 L2，编排归 L5；
- 删除重复的 prompt/command 注册。

**退出条件：** 一个插件可以在不重启主进程的情况下安装/禁用；权限越界被拒。

## 9. Step 7：L6 运输

- Go 边缘：`services/gateway` 先测试，后灰度；切 nginx 前必须透传 `X-Spark-Token`；
- Python API：`FastAPI/Starlette` + `sse-starlette`；保留 `/api` 语义；
- CLI：`cli.py` 拆 `transport/cli/commands/*`；
- TUI/ACP/A2A 保留 Python；
- 远程/relay 先保安全边界。

**退出条件：** SSE 回放一致；Go/Python 两种入口同一会话可切换；回退 <1 分钟。

## 10. Step 8：L7 界面

- 对话第一屏；设置/项目/能力/设备收进内部配置；
- 先换通用组件：Radix/shadcn、cmdk、sonner、lucide、i18next、RHF+zod；
- `SettingsModal` 按设置域拆；
- 删除 `MobileShell` 遗留、旧页面、重复图标；
- 前端类型由 OpenAPI 生成；删除手写第三套类型。

**退出条件：** 390×844 + 1440×900 无横向溢出；对话首屏可新建/流式/停止/审批；构建通过。

## 11. Step 9：L8 控制面

- 复用 L0/L2，不复制会话模型；
- 多租户、OIDC、Casbin、文档/会议/表格；
- 与本地 Web 共用一个 Repository 协议。

**退出条件：** 本地模式不依赖控制面；控制面单独启动不影响本地。

## 12. Step 10：L9 交付

- 本地构建、手动验证、SBOM、许可证清单；
- 发布链等平台稳定后再建；
- 不恢复 GitHub 自动部署/自动合并/镜像；
- 服务器恢复时另起部署项目，不把 Spark 代码绑回单台机器。

## 13. 每块积木的验收模板

```text
积木：L? <名称>
契约：<路径>
旧实现：<路径>
新实现：<路径>
开关：<环境变量/功能开关>
基线：<p50/p95/内存/错误率>
结果：<数字>
回退：<命令/时间>
测试：<通过数量>
结论：保留 / 回退 / 继续
```

没有这 10 行，不算完成。
