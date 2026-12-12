# Spark 分层积木（L0–L9）

> 这不是“目录美化”，而是重建时的依赖顺序。每一层只允许依赖它下面的层；跨层调用必须经过契约。
> 目标不是把所有代码搬去别的语言，而是把可替换的部分变成真正的积木。

## 0. 先定三条硬规则

1. **层内高内聚，层间低耦合。** 一个文件大不是罪，混合了 5 个业务域才是罪；拆文件必须按业务边界拆，不按行数切。
2. **先冻结契约，再换实现。** 任何 Go/Rust/前端库替换，都先有 Protocol/JSON Schema/契约测试，否则就是换一种写法继续耦合。
3. **不为迁移而迁移。** 只有并发、CPU、安全边界或可维护性有可量化收益时才换语言；否则 Python 继续做，别把开发效率换掉。

## 1. 积木总表

| 层 | 名称 | 负责什么 | 当前主要落点 | 目标语言/生态 | 重建动作 |
|---|---|---|---|---|---|
| **L0** | 契约与领域 | 实体、错误码、事件、端口 Protocol、JSON Schema | 目前散在 `config.py`、`types`、`web/api_spec.py`、`control/models.py`；没有真正的 `domain/ports` | Python dataclass/Protocol + JSON Schema；语言中立 | 先抽 `domain/`、`ports/`、`contracts/`；冻结 HTTP/SSE/工具/存储契约 |
| **L1** | 平台基础 | 配置、路径、日志、密钥、进程、平台兼容 | `config.py`、`platform_compat.py`、`proc.py`、`paths` 逻辑 | Python + Pydantic Settings；日志用 stdlib/structlog | 配置只依赖 paths；密钥只从环境/钥匙串读；去掉全局单例耦合 |
| **M1** | 模型能力契约（纵向） | 推理档、原生工具、结构化通道、上下文窗口；不新增横向层 | `capabilities.py`、`providers/`、`structured.py`、`ModelProfile` | Python + Pydantic；契约 JSON 可序列化 | 见 `MODEL_CAPABILITY.md`；与审批/上下文正交 |
| **M2** | 上下文预算（纵向） | 窗口/输出预留/工具分账、构建优先级、压缩水位、溢出恢复、状态面板 | `core/context_budget.py`、`core/context.py`、`core/context_window.py`、`core/loop.py`、`ContextMeter` | Python + React；预算 JSON 可序列化 | 见 `CONTEXT_BUDGET.md`；`limit` 字段保持 `context.max_context_tokens` |
| **L2** | 存储与状态 | 会话、消息、检查点、队列、租约、设备、配额、审计、记忆索引 | `store.py`、`memory/`、`task_queue.py`、`automations.py`、`control/models.py` | 本地 SQLite / 平台 PostgreSQL；SQLAlchemy 2 + Alembic | 用 Repository 接口统一；删除 raw SQL 迁移；消息/检查点先双写对账 |
| **L3** | Agent 运行时 | 回合循环、上下文、压缩、计划、审批、恢复、子代理 | `core/`（5,765 行）、`providers/`（2,922 行） | **Python 保留**（LangGraph + LiteLLM） | 抽 `AgentRuntime`、`TurnState`；Provider 只做适配，不把 100 家厂商搬走 |
| **L4** | 工具与执行 | 文件、Shell、PTY、沙箱、浏览器、Git、LSP、索引、MCP 工具 | `tools/`（8,245 行）、`sandbox.py`、`pty/`、`edit/`、`lsp/`、`symbol_graph.py`、`semantic_index.py` | Python 编排；Rust 只做执行/索引热点；Go 做 MCP 网关 | 先抽 `ports/tool.py`、`ports/exec.py`；Rust 只在有基准后接 sidecar |
| **L5** | 扩展与知识 | Skills、插件、命令、提示词、Hooks、知识库、记忆抽取 | `skills.py`、`plugins.py`、`slash.py`、`prompts/`、`hooks.py`、`knowledge.py` | Python + 标准 manifest；插件走独立进程 | 插件 SDK 化；提示词按命名空间拆；不把插件运行时塞进主进程 |
| **L6** | 运输层 | HTTP/SSE、CLI/TUI、ACP/A2A、relay、远程访问 | `web/`（11,473 行）、`cli.py`（3,905 行）、`tui/`（847 行）、`acp_server.py`、`a2a_server.py`、`relay.py` | **Go 做边缘**（`services/gateway`）；Python 做 API/CLI/TUI；TS 不做后端 | A2A 已由官方 SDK + Starlette 承接；Web HTTP/SSE 仍待迁 FastAPI/Starlette；Go 边缘先影子再切 |
| **L7** | 产品界面 | 对话优先 Web、设置、工作台、移动布局、审批卡 | `web/src/`（79 TS/TSX，24,144 行） | React + Vite + Tailwind；原生 `<dialog>`、cmdk、sonner、lucide-react、TanStack Virtual、Zustand；i18n 保留静态词典 + 构建门禁 | 弹窗/命令面板/Toast/图标已换成熟实现；API 客户端与服务端框架仍待合同/ASGI 迁移 |
| **L8** | 企业控制面 | 多租户、OIDC、授权、文档/会议/表格、审计 | `control/`（4,802 行） | Python FastAPI + SQLAlchemy + Alembic + Authlib/Casbin | 与本地 Web 共用 domain/ports；不复制第二套会话模型 |
| **L9** | 交付与运维 | 打包、安装、部署、可观测、发布、品牌 | `deploy/`、`scripts/`、`perf/`、`docs/`、`brand/` | 手动脚本 + SBOM；不恢复自动部署 | 先保证本地可构建、可诊断；发布链等平台稳定后再建 |

## 2. 每层的“可替换边界”

### L0 契约层

必须产出：

- `domain/`：Session、Turn、Message、Approval、ToolCall、Checkpoint、Lease、Device、Tenant 等实体；
- `ports/`：`LLM`、`Tool`、`Storage`、`ExecSandbox`、`EventSink`、`IndexService`；
- `contracts/`：HTTP 请求/响应、SSE 事件、工具参数 JSON Schema、错误码；
- 契约测试：同一组输入，Python/Go/Rust 实现输出必须等价。

**判断标准：** 如果换语言还要改 Python 业务代码，说明契约没抽干净，不准换。

### L1 平台层

- 配置只依赖路径解析，不反向 import Agent/Web；
- 日志、OTel、密钥、平台差异有单一入口；
- 所有密钥只从环境变量/钥匙串/`$SPARK_HOME` 读，不进入仓库。

> **M1（模型能力契约）**是纵向契约，不占新的 L 编号：`spark/capabilities.py`
> 定义，`ModelProfile` 声明，Provider/structured/context 消费，Web 只读展示。
> 它回答“模型能不能、以多深做”，与审批（允不允许）、上下文（给它看什么）
> 正交。详见 `MODEL_CAPABILITY.md`。

### L2 存储层

- 本地模式：SQLite，单机、零配置；
- 平台模式：PostgreSQL，多租户、并发、审计；
- 两种模式共用 Repository 协议，不共用 raw SQL；
- 迁移统一走 Alembic，不再手写 v1-v8；
- 会话/队列/租约/设备/配额/审计是第一批；消息、检查点后迁，先双写对账。

### L3 Agent 运行时

- 保留 Python：LangGraph 的生态、Provider SDK、提示词工程都在 Python；
- 抽 `AgentRuntime` 与 `TurnState`，把循环、计划、工具执行、审批、恢复分开；
- Go/Rust 只通过端口调用，不重写 Agent 语义。

### L4 工具与执行层

- Python 负责工具语义、参数校验、审批、脱敏；
- Rust 只接“长期占 CPU/安全边界”的活：PTY/进程监督、原子写、diff/patch、索引/符号图、tokenizer；
- Go 只接 MCP 多服务器网关与长连接；
- 浏览器继续用 Playwright，不自造浏览器协议。

### L5 扩展层

- Skills/插件/命令/提示词都有 manifest 与版本；
- 插件工具走独立进程，不进主进程；
- 知识库/记忆是 L2 的索引 + L5 的编排，不把 Chroma 当唯一真相。

### L6 运输层

- Go 边缘：TLS 终止后的 HTTP/2、SSE 直通、鉴权、限流、静态资源；
- Python API：业务 API 的唯一语义来源；
- CLI/TUI：Typer/Textual 保留；
- ACP/A2A：协议层保留 Python，不为“统一语言”重写；
- 远程/relay：先保安全边界，再谈性能。

### L7 产品界面

- 对话永远是第一界面；设置、项目、能力、设备是内部配置面，不占一级导航；
- 组件优先：原生 `<dialog>` 做弹窗（Radix 仅在需要组合式菜单时引入）；cmdk 做命令面板；sonner 做 Toast；lucide 做通用图标；i18n 保留静态词典 + 构建门禁；表单继续用受控组件，不为设置页引入整套表单框架；
- 只保留产品特有的对话时间线、审批卡、工作台布局、模型状态条。

### L8 企业控制面

- 独立进程，复用 L0/L2；
- 不复制本地 Web 的会话模型；
- 文档/会议/表格是辅助工作流，不是产品身份。

### L9 交付与运维

- 本地构建、手动验证、SBOM、许可证清单；
- 不恢复 GitHub 自动部署/自动合并/镜像；
- 生产已上线；发布只走 `/_ops` 网关，线上验证以发布后的冒烟与健康检查为准，不恢复自动部署。

## 3. 从底向上重建顺序

```text
L0 契约
  ↓
L1 平台基础 → L2 存储
  ↓
L3 Agent 运行时
  ↓
L4 工具与执行
  ↓
L5 扩展与知识
  ↓
L6 运输层（Go 边缘 + Python API）
  ↓
L7 产品界面
  ↓
L8 企业控制面
  ↓
L9 交付与运维
```

每一层完成条件：

1. 契约测试通过；
2. 旧实现仍可回退；
3. 至少一个真实调用方切到新实现；
4. 有可观测指标（延迟、内存、错误率、回滚次数）；
5. 文档与 `MODULE_MAP` 同步。

## 4. 反模式（明确禁止）

- 按行数硬切文件，切完 import 仍然互相穿透；
- 为了“用 Go”把 Agent 循环搬走；
- 为了“用 Rust”重写 `tiktoken`/`tree-sitter` 已经做过的底层；
- 为了“统一”把 CLI/TUI/ACP 全部塞进 HTTP；
- 为了“平台化”复制第二套会话/租约/权限模型；
- 为了“自动化”恢复自动合并、自动部署、自动镜像；
- 为了“开源”把项目许可证改回 MIT。
