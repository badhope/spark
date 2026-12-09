# 严格评审：哪些东西不合理，为什么

> 这是对现有 Spark 的自我质疑，不是产品宣传。结论按“会不会拖慢重建”排序。

## 1. 大文件：不是行数问题，是职责混装

| 文件 | 行数 | 实际混了什么 | 真正的拆法 |
|---|---:|---|---|
| `web/src/components/SettingsModal.tsx` | 2,649 | 模型、Agent、安全、显示、记忆、MCP、Skills、Prompts、Plugins、知识库、项目、定时任务、Wiki、调试、高级、远程 — 16 个域 + 表单 + 弹窗 + 校验 | 先按设置域拆 feature 目录；表单换 RHF+zod；Dialog/Tabs 换 Radix；不按 500 行硬切 |
| `src/spark/cli.py` | 3,905 | 30+ 命令、参数解析、业务调用、输出格式、IDE/MCP/PR/队列全塞一起 | `transport/cli/commands/*`，`cli.py` 只做注册表；命令与业务 service 分离 |
| `src/spark/store.py` | 1,952 | 会话、消息、检查点、队列、自动化、计费、FTS、迁移 | 按 Repository 域拆；SQL 统一 SQLAlchemy；迁移交 Alembic |
| `src/spark/web/` | 11,473 | HTTP、SSE、路由、鉴权、远程、推送、静态、控制面桥 | Go 边缘 + Python API 分层；`FastAPI/Starlette` 替换 stdlib HTTP；`sse-starlette` 替换手写 SSE |
| `src/spark/tools/` | 8,245 | 文件、Shell、Git、浏览器、MCP、Notebook、搜索、PR | registry 拆 catalog/validation/policy；工具按域放 `tools/builtin/`；浏览器保留 Playwright |
| `web/src/i18n.ts` | 2,360 | 词典、类型、格式化、fallback、key 校验 | i18next + 分命名空间 JSON；保留构建期 key 门禁 |

**严格结论：** 这些文件不是“员工不努力”，是架构没有 ports、没有 feature 边界、没有统一基础设施。直接拆文件只会得到 10 个仍然互相 import 的中型文件。

## 2. 手写：哪些该留，哪些是重复造轮子

| 手写内容 | 判断 | 理由 |
|---|---|---|
| Agent loop / 工具语义 / 审批 / 沙箱策略 | **保留** | 这是产品差异与安全边界，不是通用框架能替代的 |
| HTTP router / SSE / 静态服务 | **替换** | FastAPI/Starlette + Go 边缘；手写线程服务器不是竞争力 |
| SQLite 访问 + v1-v8 迁移 | **替换** | SQLAlchemy + Alembic；手写迁移是长期债 |
| 前端 i18n / 图标 / Dialog / Menu / Toast / 命令面板 / 表单校验 | **替换** | i18next、lucide、Radix、sonner、cmdk、RHF+zod 都是成熟 MIT/ISC |
| 前端类型 + fetch 封装 | **部分替换** | 由 OpenAPI 生成；保留流式事件的薄客户端 |
| 浏览器协议 / MCP JSON-RPC | **不手写** | Playwright、官方 MCP SDK 已经在用，继续用 |
| 代码解析 / tokenizer | **不重复写** | tree-sitter / tiktoken 已经是底层实现；自己再包一层没有收益 |

**严格结论：** 手写比例高，不是因为“可控”，而是因为早期没有选型。现在选型要按许可证、维护成本、体积、可替换性打分，不按“能不能写”打分。

## 3. 生态：当前这套前端不像平台

现状问题：

- React 19 + Vite + Tailwind + Zustand 是好的底座，但缺少 **组件库、表单、i18n、服务端状态、命令面板、Toast、图标** 的成熟层；
- 24,144 行 TS/TSX、79 个文件，却没有前端单元测试；只靠 Python Playwright 兜底；
- 三套类型来源：`openapi.json`、生成的 `api/schema.ts`、手写 `types.ts/api.ts`；生成文件没人 import；
- 没有路由/深链状态模型，页面级状态靠 `uiStore` 手写；
- 设置页是一个 2,649 行的巨型弹窗，实际上是 16 个产品域塞在一起。

**建议选型（全部可商用开源）：**

| 能力 | 选型 | 许可证 |
|---|---|---|
| 基础 UI / Dialog / Tabs / Menu | Radix UI 或 shadcn/ui | MIT |
| 图标 | lucide-react | ISC |
| 命令面板 | cmdk | MIT |
| Toast | sonner | MIT |
| 表单 + 校验 | react-hook-form + zod | MIT |
| 多语言 | i18next + react-i18next | MIT |
| 服务端非流式状态 | TanStack Query | MIT |
| 虚拟列表 | TanStack Virtual（已用） | MIT |
| 代码高亮 | highlight.js（已用）/ shiki | BSD / MIT |
| diff 渲染 | react-diff-view 或成熟 diff 组件 | MIT |

**不引入：** 第二套设计系统、第二套状态管理、第二套请求库、第二套 i18n。每多一套，都是未来迁移成本。

## 4. 生态许可证：MIT 是错的

- 原 `LICENSE` 是 MIT，意味着任何人可以商用、闭源分发、二次销售；这与“商用要联系我们”冲突。
- 已改为 **PolyForm Noncommercial 1.0.0**：允许学习、研究、修改、非商业自托管；商用必须单独授权。
- 这不是 OSI 开源许可证，文档里不能再写“open-source”；应写 **source-available / 源码可见**。
- 依赖侧：默认路径已移除 GPL 的 `extract-msg`；`pywebview[qt]` 会拉 PyQt6 GPL，只保留为可选桌面路径，不进入默认商业发行物；`psycopg` LGPL、`pywebpush`/`pathspec`/`axe-core` MPL 属于可商用但有义务，发布前法务复核。

## 5. 测试与自动化：不能一刀切

用户要求“没用的测试、自动化全部删”。我执行的边界是：

**删：**

- VSCode 扩展的测试与 `verify_vscode.py`；
- 已删除表面的测试（Orval/OpenAPI 快照、旧 MobileShell 相关）；
- 全部 GitHub 自动流水线：release、build-exe、publish、mirror、auto-merge、PR 机器人、docs、evals、security、dependabot；
- 一次性临时脚本、缓存、`patch_*.py`、旧截图目录。

**保留：**

- `tests/` 中的核心回归测试；
- `scripts/check_complexity.py`、`check_perf_budget.py`、`baseline_report.py` 等手动质量门；
- 因为它们不是“自动化”，而是重建时的安全网。把测试全删，等于拆积木不系安全带。

**严格结论：** “删测试”不是重构，是赌博。可以删旧表面的测试，不能删核心契约测试。

## 6. 语言迁移：Python 不是问题，乱搬才是

- Python 66k 行里，Agent 内核、Provider、工具语义、提示词、CLI/TUI 都是生态密集型，搬走会让迭代速度下降；
- Go 的优势是连接/并发/状态面，不是写 Agent；
- Rust 的优势是 CPU/安全边界，不是写业务；
- 当前 Rust 已有 `crates/exec`、`crates/index` 代码主干，但工具链未装、默认 `exec_backend=python`；不能把代码主干写成已迁移；
- `tiktoken`、`tree-sitter` 已经是 Rust/C 底层，自己再写一层是重复造轮子。

**严格结论：** 先 Go 边缘，再 Postgres 状态面，再 Rust 执行/索引影子；每一步用基准证明 ≥30% 收益，否则留 Python。

## 7. 产品结构：对话优先是对的，但执行不彻底

- 新壳已经是“对话第一屏”，但旧 `MobileShell`、旧页面、旧 `PlatformPage` 值、旧 `filesOpen/browserOpen` 还在；
- 设置/项目/能力/设备仍应只是内部配置，不应再变成一级导航；
- 手机端不是“缩小版桌面”，而是“对话 + 抽屉 + 配置页”；
- 桌面端是“300px 会话侧栏 + 主对话”，`Mod+\` 折叠；
- 这些已经在新 `PlatformShell` 做了，但需要继续清理旧状态和旧组件，避免两套 IA 漂移。

## 8. 最后一句

Spark 的问题不是“代码不够多”，而是**边界没有冻结、通用能力手写太多、产品面和平台面混在一起**。重建的正确顺序是：先契约，再存储，再 Agent，再工具，再运输，再 UI；不是先换语言。
