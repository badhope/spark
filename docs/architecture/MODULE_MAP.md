# 模块到积木层的映射

> 以 2026-12-03 的 `refactor/platform-cleanup` 为基线。行数为当前源码粗算，用于判断拆分层级，不作为验收数字。
> 路径是“落点”，不是“目标目录”；重建时会迁到 `domain/ports/app/adapters/transport`。

## L0 契约与领域

| 当前落点 | 行数/规模 | 现在装了什么 | 重建目标 |
|---|---:|---|---|
| `src/spark/config.py` | 1,330 | 配置模型、默认值、读写、环境变量、部分路径逻辑 | `platform/config/` + `domain` 值对象；配置不再反向依赖业务 |
| `src/spark/web/api_spec.py` | 约 200 | OpenAPI 3.1 声明（可选 FastAPI） | `contracts/http.json` / OpenAPI 生成器；与前端类型同源 |
| `src/spark/control/models.py` | 约 500 | SQLAlchemy 模型 | `domain` 实体 + `adapters/storage` 映射 |
| `web/src/types.ts` + `web/src/api.ts` | 约 2,500 | 手写前端类型与 fetch | 由 OpenAPI/JSON Schema 生成；删除第三套类型 |
| 工具参数模型 | 散在 `tools/` | Pydantic Args | `contracts/tools/*.json` + 生成 Python/TS 校验 |

## L1 平台基础

| 当前落点 | 行数 | 职责 | 重建动作 |
|---|---:|---|---|
| `src/spark/config.py` | 1,330 | 配置与路径混在一起 | 拆 `platform/config/{schema,sources,paths}.py` |
| `src/spark/platform_compat.py` | 少量 | Windows/路径兼容 | 并入 `platform/paths.py` |
| `src/spark/proc.py` | 中等 | 进程/命令执行 | 并入 `platform/process.py`，与 `sandbox` 分界 |
| `src/spark/otel.py` | 中等 | OTel 初始化 | 保留，配置从 `platform` 注入 |
| `src/spark/sanitize.py` | 中等 | 脱敏 | 保留，补契约测试 |

## L2 存储与状态

| 当前落点 | 行数 | 职责 | 重建动作 |
|---|---:|---|---|
| `src/spark/store.py` | 1,952 | 会话、消息、检查点、队列、自动化、计费、FTS、迁移 | 拆 `adapters/storage/sqlite/{sessions,messages,checkpoints,queue,automations,billing}.py`；`store.py` 只做门面 |
| `src/spark/memory/` | 1,734 | 向量记忆、抽取、检索 | 保留 Chroma 适配；抽 `ports/memory.py` |
| `src/spark/task_queue.py` | 约 500 | 进程内队列 | 与 `store` 队列表合并；多机时换 Postgres/Go |
| `src/spark/automations.py` | 约 300 | cron 任务 | 产品功能保留；调度与存储分离 |
| `src/spark/control/models.py` + `migrations/` | 约 500 + 迁移 | 控制面 ORM/迁移 | 统一 Alembic；本地 SQLite 也走同一套 schema 定义 |

## L3 Agent 运行时

| 当前落点 | 行数 | 职责 | 重建动作 |
|---|---:|---|---|
| `src/spark/core/` | 5,765 | 循环、图、上下文、压缩、检查点、恢复、子代理、复盘 | 抽 `AgentRuntime`、`TurnState`、`ContextBuilder`、`ApprovalGate`；保留 Python |
| `src/spark/providers/` | 2,922 | OpenAI 兼容、路由、fallback、本地模型 | 保留 Python/LiteLLM；只把传输层交给 Go |
| `src/spark/agents.py` | 中等 | 声明式专家代理 | 保留；manifest 进 L5 |
| `src/spark/workflow.py` | 中等 | YAML DAG | 保留；与队列/子代理解耦 |
| `src/spark/autopilot.py` | 较大 | 无人值守状态机 | 保留；先做有人监督闭环 |

## L4 工具与执行

| 当前落点 | 行数 | 职责 | 迁移判断 |
|---|---:|---|---|
| `src/spark/tools/` | 8,245 | 文件、Shell、Git、浏览器、MCP、Notebook、搜索、PR | Python 编排保留；`tools/registry.py` 拆 catalog/validation/policy |
| `src/spark/sandbox.py` | 772 | 审批/命令过滤/沙箱策略 | Python 策略保留；Rust 只做执行 sidecar |
| `src/spark/pty/` | 330 | 真 PTY | Rust `spark-exec` 候选（先基准） |
| `src/spark/edit/` | 553 | diff/patch/原子写 | Rust `spark-exec` 候选（安全边界） |
| `src/spark/lsp/` | 2,323 | LSP 工具 | 保留 Python；不重写语言服务器 |
| `src/spark/symbol_graph.py` | 613 | tree-sitter 符号图 | Rust `spark-index` 候选；先与 Python 并行比对 |
| `src/spark/semantic_index.py` | 561 | 代码向量索引 | Rust/Python 先不换；先测召回与 CPU |
| `src/spark/mcp_registry.py` | 430 | 多 MCP 服务器 | Go `spark-mcpd` 候选（长连接/隔离） |
| `src/spark/tools/browser.py` | 2,185 | Playwright 浏览器 | 保留 Python + Playwright；不自造浏览器协议 |

## L5 扩展与知识

| 当前落点 | 行数 | 职责 | 重建动作 |
|---|---:|---|---|
| `src/spark/skills.py` | 中等 | Skills 扫描/加载 | 保留；manifest/版本化 |
| `src/spark/plugins.py` | 较大 | 插件安装/权限/执行 | 独立进程 + SDK；不要塞进主进程 |
| `src/spark/slash.py` | 中等 | 自定义命令 | 保留；与 prompts 分离 |
| `src/spark/prompts/` | 约 1,000 | 系统提示词 | 按任务/工具/安全命名空间拆 |
| `src/spark/hooks.py` | 中等 | 生命周期 hooks | 保留；插件 hook 走独立进程 |
| `src/spark/knowledge.py` | 较大 | 知识库 BM25/向量 | 保留；向量存储归 L2 |

## L6 运输层

| 当前落点 | 行数 | 职责 | 目标 |
|---|---:|---|---|
| `src/spark/web/` | 11,473 | HTTP/SSE/路由/远程/推送 | Python API 用 FastAPI/Starlette + sse-starlette；Go 边缘负责连接/鉴权/限流/静态 |
| `src/spark/cli.py` | 3,905 | 30+ 命令 | 拆 `transport/cli/commands/*`；`cli.py` 只做注册表 |
| `src/spark/tui/` | 847 | Textual TUI | 保留 |
| `src/spark/acp_server.py` | 中等 | ACP | 保留 Python；不为统一语言重写 |
| `src/spark/a2a_server.py` | 中等 | A2A | 保留 Python |
| `src/spark/relay.py` | 中等 | 出站 relay | 保留；安全边界优先 |
| `services/gateway/` | 947 Go | Go 边缘影子 | 已提升为 `services`；先测试、后灰度、再切 nginx |

## L7 产品界面

| 当前落点 | 规模 | 职责 | 重建动作 |
|---|---:|---|---|
| `web/src/platform/` | 约 2,000 | 对话壳、会话侧栏、我的/设备 | 保留对话优先 IA；删除旧 MobileShell |
| `web/src/components/` | 约 12,000 | 聊天、审批、设置、工作台、终端、图 | Dialog 用原生 `<dialog>`（嵌套复杂时再引 Radix）；命令面板用 cmdk；toast 用 sonner；其余按域继续拆 |
| `web/src/components/SettingsModal.tsx` | 2,600+ | 16 个设置页混在一个文件 | 先按 tab 缓存/懒加载；后续拆 `settings/{model,agent,security,display,memory,mcp,skills,...}`；表单保留受控组件 |
| `web/src/i18n.ts` | 2,360 | 自写双语字典 + 校验 | 保留静态词典与构建期 key 检查；不为少量文案引入运行时 i18n 框架 |
| `web/src/components/icons.tsx` | 约 100 | lucide 包装 + 品牌图标 | 通用图标用 lucide-react；只保留 `IconSpark` 品牌渐变 |
| `web/src/store/` | 约 3,000 | Zustand 会话/运行时/UI | 保留 Zustand；非流式服务端状态可接 TanStack Query |
| `web/src/index.css` | 1,159 | 设计令牌/工具类 | 保留 Tailwind 令牌；组件样式下沉到组件 |

## L8 企业控制面

| 当前落点 | 行数 | 职责 | 重建动作 |
|---|---:|---|---|
| `src/spark/control/app.py` | 中等 | FastAPI 控制面 | 保留 FastAPI；复用 `domain`/`ports` |
| `src/spark/control/` | 5,580 | 多租户、OIDC、授权、文档、会议、表格 | 拆 `control/{auth,tenancy,office,audit}.py`；不复制本地会话模型 |
| `migrations/versions/` | 迁移 | Alembic | 统一 schema；禁止再写 raw v1-v8 |

## L9 交付与运维

| 当前落点 | 规模 | 现状 | 重建动作 |
|---|---:|---|---|
| `scripts/` | 5,241 行（30 文件） | 安装、基准、截图、发布、评测混杂 | 只留 `check_complexity.py`、`check_perf_budget.py`、`baseline_report.py`、`install.sh/ps1`；删除一次性截图/发布/评测脚本 |
| `deploy/` | compose + keycloak | 生产部署 + 企业面参考 | 生产使用 `deploy/spark` 与 `deploy/ops`，以 `docs/DEPLOY_OPS.md` 为准；`deploy/keycloak` 仅企业面参考 |
| `perf/` | 预算 JSON | 性能基线 | 保留，手动跑 |
| `docs/` | 94 个 Markdown | 大量历史评审 | 当前文档加“历史”标记；不再复制旧结论 |
| `brand/` | 品牌资产 | 可保留 | 不再自动生成扩展图标 |
