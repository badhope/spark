# 语言迁移矩阵与效率判据

> 结论先行：**Go 管连接和状态，Rust 管执行热点，Python 管思考和工具语义，TypeScript 管界面。**
> 不是“Python 全部换掉”。全量搬家会把开发效率、Provider 生态和 Agent 迭代速度一起换没。

## 1. 什么时候才允许迁移

同时满足任意一条，才进入候选：

| 触发条件 | 量化门槛 | 目标语言 |
|---|---|---|
| 长连接/高并发 | 单进程 >500 条 SSE，或 p95 建连 >200ms，或线程数随连接线性增长 | Go |
| CPU 热点 | 连续 profile 中单模块 >30% CPU，且优化后 p95 提升 ≥30% | Rust |
| 安全边界 | 进程执行、文件原子写、补丁应用、密钥隔离 | Rust |
| 多租户状态面 | 需要 Postgres、租约、配额、审计、跨进程 worker | Go |
| 纯前端交互 | 浏览器 UI、流式渲染、移动布局 | TypeScript |

不满足就留 Python。**代码少于 1,000 行、没有 profile 证据、没有契约测试的模块，不迁。**

## 2. 逐模块矩阵

> 行数为 2026-12-09 快照；模块拆分后以 `find … | xargs wc -l` 为准，不再把手抄数字当契约。

| 模块 | 当前 | 行数/规模 | 目标 | 决策 | 理由 |
|---|---|---:|---|---|---|
| HTTP 边缘 / SSE / 鉴权 / 限流 / 静态 | `web/` | 14,270 行 | **Go** + Python API | 未切流 | 线程模型不匹配；`services/gateway` 14 tests；生产仍由 Caddy + Python 边缘承载 |
| 会话 / 队列 / 租约 / 设备 / 配额 / 审计 | `adapters/storage/sqlite` | 2,384 行 | **Postgres**（Go 仅边缘候选） | 第二阶段 | 只迁状态面；消息/检查点后迁，先双写 |
| Agent 内核 / 提示词 / 工具语义 | `core/`、`tools/` | 约 14,545 行 | **Python 保留** | 不迁 | LangGraph、Provider SDK、工具生态都在 Python；迁走等于自断迭代 |
| Provider 接入 | `providers/` | 3,363 行 | **Python 保留** | 不迁 | LiteLLM 覆盖 100+ 厂商；自己写适配是负收益 |
| PTY / 进程监督 / 沙箱执行 | `pty/`、`sandbox.py` | 1,148 行 | **Rust `spark-exec`** | 代码主干，未接默认 | 安全边界；代码已存在，但工具链未装、默认 `exec_backend=python` |
| diff / patch / 原子写 | `edit/` | 566 行 | **Rust `spark-exec`** | 代码主干，未接默认 | 写入安全边界；先做 Python/Rust 输出等价测试 |
| 代码索引 / 符号图 / repo map | `symbol_graph.py`、`semantic_index.py`、`repo_map.py`、`lsp/tools.py` | 2,262 行 | **Rust `spark-index`** | 候选，未接默认 | CPU/内存热点；先 profile，不能凭感觉 |
| tokenizer / 计费 | `core/tokens.py` | 135 行 | **已由 Rust 底层承担** | 不新写 | `tiktoken` 本身就是 Rust 实现；再包一层没有收益 |
| MCP 多服务器网关 | `mcp_registry.py` | 807 行 | **Go `spark-mcpd`** | 候选 | 长连接/进程隔离；先有协议与健康检查 |
| CLI / TUI | `cli.py`、`tui/` | 1,344 行 | **Python 保留** | 不迁 | Typer/Textual 生态；Go 重写只省启动时间，不省维护 |
| ACP / A2A | `acp_server.py`、`a2a_server.py` | 1,167 行 | **Python 保留** | 不迁 | 协议语义与 Agent 紧耦合；没有性能瓶颈 |
| 企业控制面 | `control/` | 5,580 行 | **Python 保留** | 不迁 | FastAPI 生态；多租户是业务复杂度，不是语言问题 |
| 前端 | `web/src/` | 20,170 行 TS/TSX | **TypeScript 保留** | 不迁 | React/Vite 生态；换语言只会换一套 UI 问题 |
| 数据库引擎 | SQLite / Postgres | — | **不换“语言”** | 统一访问层 | 本地 SQLite、平台 Postgres；用 SQLAlchemy/Alembic 统一，不重写 SQL |

## 3. Go 边缘的切流条件

`services/gateway` 现在是生产候选，不是线上入口。

必须全部满足才切 nginx：

1. `go test ./...` 14/14 通过；
2. SSE 回放集（至少 50 条真实会话）逐帧对比，事件顺序/字段/结束帧一致；
3. nginx **透传客户端 `X-Spark-Token`**，不能覆盖成固定值；否则所有设备退化成同一身份；
4. 限流/鉴权/静态资源/`/readyz` 四项冒烟；
5. 回退演练：nginx upstream 指回 Python `127.0.0.1:8080`，1 分钟内恢复；
6. 观察 7 天无回退，才删 Python 边缘的重复路径。

**生产已上线，但 Go 边缘不是线上入口。** 以上是切流条件；没有完成 50 条真实会话回放与 7 天观察前，不要做“线上验证通过”的假结论。

## 4. Rust 的前置条件

当前仓库已有 `crates/exec`、`crates/index` 代码主干（约 1,339 行 Rust 源码），但开发机没有 `cargo`，CI 也没有 Rust job。`docs/refactor/QUEUE.md` 的 `cargo test --workspace` 13 passed 是 2026-12-04 的历史记录，不能当作当前已验证。

所以：

- 默认 `exec_backend="python"`，Rust 只接入了可选的 `write_atomic`；不是默认执行路径；
- 先在 CI 装工具链并复跑 `cargo test --workspace`，再谈切换；
- 先做 `sandbox.exec` / `edit.apply_patch` 两个最窄接口的影子对比；
- 只有 Rust 输出与 Python 逐字节/逐字段等价，才允许切一个调用方；
- 没有基准证明 ≥30% 收益，就保留 Python，不为了“语言多样性”写 Rust。

## 5. 数据库决策

| 场景 | 方案 | 不做什么 |
|---|---|---|
| 单机/本地 | SQLite + Repository | 不引入 Postgres，不把本地模式变复杂 |
| 平台/多租户 | PostgreSQL + SQLAlchemy + Alembic | 不手写 v1-v8 迁移，不让两套模型漂移 |
| 会话/消息/检查点 | 先双写、后切读 | 不做一次性大爆炸迁移 |
| 队列/租约/设备/配额/审计 | 首批迁 Postgres/Go | 不把消息正文一起搬走 |

## 6. 前端生态替换表（不是“重写”，是换掉手写轮子）

| 现在手写/自建 | 替换为 | 许可证 | 处理 |
|---|---|---|---|
| `i18n.ts` 2,360 行 | `i18next` + `react-i18next` | MIT | 按命名空间拆 JSON；保留构建期 key 对齐 |
| `SettingsModal.tsx` 2,649 行 | 按设置域拆 + `react-hook-form` + `zod` | MIT | 先拆 model/agent/security/display；不一次改完 |
| `icons.tsx` 手绘图标 | `lucide-react` | ISC | 保留品牌图标，其余替换 |
| 自写 Dialog/Menu/Tabs/Toast | Radix UI / shadcn/ui + `sonner` | MIT | 先替换弹窗/菜单/Toast，再动布局 |
| 自写命令面板 | `cmdk` | MIT | 保留命令注册表，UI 换库 |
| 手写 fetch 类型 | OpenAPI/JSON Schema 生成 | MIT/Apache | 先冻结 API，再生成 TS 类型；删除 `api/schema.ts` 死文件 |
| 非流式请求手写缓存 | TanStack Query | MIT | 只接 sessions/status/models；SSE 流仍走 store |
| 自写 diff 渲染 | `react-diff-view` 或成熟 diff 组件 | MIT | 先做只读预览，不换审批语义 |
| 自写代码高亮 | `shiki` 或 `highlight.js` | MIT/BSD | 已有 highlight.js，可保留；不重复引入两套 |

**不替换：** 对话时间线、审批卡、工具块、工作台布局、模型状态条。这些是产品差异，不是通用组件。

## 7. 后端生态替换表

| 现在手写/自建 | 替换为 | 许可证 | 备注 |
|---|---|---|---|
| stdlib `ThreadingHTTPServer` + 手写 router | FastAPI/Starlette | MIT/BSD | Python API 语义层；Go 边缘仍可前置 |
| 手写 SSE | `sse-starlette` | BSD-3 | 已声明未使用，直接接 |
| raw sqlite3 + 手写 v1-v8 | SQLAlchemy 2 + Alembic | MIT | 本地/平台双后端 |
| 手写重试/退避 | `tenacity` | Apache-2.0 | 已声明，统一使用 |
| 手写配置读取 | Pydantic Settings | MIT | 已在用，继续 |
| 手写 MCP JSON-RPC | 官方 `mcp` SDK | MIT | 已在用，不重写 |
| 手写 OTel 初始化 | OpenTelemetry SDK | Apache-2.0 | 已用，收口到 platform |

## 8. 迁移收益记录表

每个迁移必须填：

| 字段 | 要求 |
|---|---|
| 基线 | 迁移前 p50/p95、内存、错误率、CPU |
| 目标 | 迁移后同条件数字 |
| 收益 | 延迟/内存/并发/安全边界，至少一项 ≥30% |
| 回退 | 开关、回退命令、回退时间 |
| 契约 | 测试路径与真实回放集 |
| 结论 | 保留/回退/继续 |

没有这张表，不批准迁移。
