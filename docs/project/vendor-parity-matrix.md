# 三家官方功能对照矩阵（M1–M4 收口基线）

> 目的：把 Cursor、Claude Code、Codex 官方能力拆成有限、可验收的 Spark 工作项，避免“全部大厂功能”变成无边界的口号。
>
> 官方来源：
> - Cursor Docs：https://cursor.com/docs ，文档索引 https://cursor.com/llms.txt
> - Cursor Agent：https://cursor.com/docs/agent/overview.md ；Cloud Agents：https://cursor.com/docs/cloud-agent.md
> - Claude Code Overview：https://code.claude.com/docs/en/overview
> - Claude Code Subagents：https://code.claude.com/docs/en/sub-agents
> - Claude Code Hooks：https://code.claude.com/docs/en/hooks
> - Claude Code Skills：https://code.claude.com/docs/en/skills
> - Claude Code Checkpointing：https://code.claude.com/docs/en/checkpointing
> - Codex：https://developers.openai.com/codex/ ；CLI：https://developers.openai.com/codex/cli/
> - Codex Cloud：https://developers.openai.com/codex/cloud/ ；IDE：https://developers.openai.com/codex/ide/
> - Codex Security：https://developers.openai.com/codex/security/
>
> 状态口径：
> - `✅` 有实现且有契约/回归测试
> - `🟡` 有实现，缺真实端到端、平台覆盖或完整体验
> - `❌` 未实现
> - `⛔` 代码可做，但真实验收受外部资源阻塞（证书、凭据、云环境、预算）
>
> 阶段：
> - `W5` 浏览器 + PR；`W6` 多 Agent 编排；`W7` 远程/云/队列
> - `W8` 发布硬化 + 评测；`W9` 前端/品牌/四语言
> - `PERF` 性能预算；`PKG` 跨平台打包；`OPS` 运维/回滚

## A. Agent 核心与编排

| # | 能力 | 官方出处 | Spark 现状 | 缺口 / DoD | 阶段 |
|---|---|---|---|---|---|
| A1 | 多轮编码 Agent，读写文件、跑命令、自验证 | C/A/O | ✅ `AgentLoop` + 工具链 + 测试回灌 | 保持全量回归 | — |
| A2 | Plan Mode：先出计划，只读研究，批准后再改 | C/A | 🟡 plan 卡片/工具存在，无硬性只读计划门 | 计划阶段禁止写工具；批准后进入执行；补 E2E | W6 |
| A3 | Ask / Read-only / Auto / Full Access 模式 | C/A/O | ✅ 四档审批 + 沙箱 | 补前端模式解释与误触保护 | — |
| A4 | Checkpoint：自动快照、回退代码/对话/摘要 | C/A | ✅ `checkpoints.py`、时间轴回退 | 补“只回对话/只回代码”两个独立入口的回归 | — |
| A5 | 子 Agent：独立上下文、工具白名单、模型/effort 继承 | C/A | ✅ `agents.py`、`subagent_runner.py` | 真实模型端到端与并发上限证据 | W6 |
| A6 | Workflow：角色、DAG、暂停/续跑/重跑、成本上限 | C/A | ✅ `workflow.py` + Web 图 + worktree | 真实模型端到端、失败恢复证据 | W6 |
| A7 | 后台/并行 Agent 与会话监控 | C/A/O | 🟡 子 Agent 可并行，独立后台会话未产品化 | 后台会话列表、状态、取消、结果回收 | W6 |
| A8 | Agent Teams / 跨会话协作 | C/A | ❌ | 角色分工、消息总线、汇总与冲突处理 | W6 |
| A9 | 定时/自动化任务 | C/A | ✅ `automations.py`、cron/automation | 云侧定时与 GitHub 事件触发 | W7 |
| A10 | 语音输入、图片输入、设计/Canvas 模式 | C/A/O | 🟡 语音/图片已有；设计模式无 | 图片编辑/Canvas 可独立立项，不阻塞编码闭环 | W9 |

## B. 代码智能与工具

| # | 能力 | 官方出处 | Spark 现状 | 缺口 / DoD | 阶段 |
|---|---|---|---|---|---|
| B1 | 仓库地图、语义搜索、跨文件定位 | C/A/O | ✅ `repo_map.py`、`search.py`、`symbol_graph` | 大仓库索引延迟/内存预算 | PERF |
| B2 | LSP：定义/引用/悬停/符号/诊断/重命名/code action | C/A | ✅ `src/spark/lsp/` 12 项契约 | 真实 IDE 客户端冒烟 | W5 |
| B3 | 终端工具、PTY、后台进程 | C/A/O | ✅ `tools/shell.py`、`pty/`、`proc.py` | Windows PTY 真实验收 | PKG |
| B4 | 浏览器工具：点击、输入、截图、下载、trace | C/A | ✅ 24 个 `browser_*` + 侧栏 | 真实站点矩阵与站点规则回归 | W5 |
| B5 | 代码审查、diff 解释、风险提示 | C/A/O | ✅ PR review brief + diff review | 自动审查/Bugbot 级持续扫描 | W8 |
| B6 | 安全审查、漏洞修复建议 | C/O | 🟡 PR review 可读安全 diff，无独立安全扫描器 | 规则库、依赖/CVE、修复补丁闭环 | W8 |
| B7 | 多文件编辑、原子 patch、AST/语法门 | C/A/O | ✅ `edit/`、`apply_patch`、AST check | 大 patch 冲突与回滚压力测试 | W8 |
| B8 | Canvas/设计稿/图片生成编辑 | C | ❌ | 设计稿编辑、素材生成、导出 | W9 |

## C. 上下文、记忆与定制

| # | 能力 | 官方出处 | Spark 现状 | 缺口 / DoD | 阶段 |
|---|---|---|---|---|---|
| C1 | `AGENTS.md` / `CLAUDE.md` 层级指令 | C/A/O | ✅ 全局/根/子目录三层加载 | 冲突优先级与懒加载证据 | — |
| C2 | Rules / 项目约定 / 忽略文件 | C/A | 🟡 AGENTS/权限规则已有，无独立 rules 目录 | `.spark/rules/*.md` + glob 激活 + 冲突报告 | W9 |
| C3 | Skills：`SKILL.md`、按需加载、参数、子 Agent 执行 | C/A | ✅ `skills.py` + 6 目录导入 | 技能评测、版本、依赖声明 | W6 |
| C4 | Hooks：生命周期、命令/HTTP/提示词钩子、阻断 | C/A | ✅ `hooks.py` + pre/post tool | 事件覆盖表、异步/超时/失败策略 | W6 |
| C5 | MCP：client/server、工具/资源、OAuth | C/A/O | ✅ `mcp_bridge.py`、`mcp_registry.py` | OAuth 刷新与远程 MCP 真实验收 | W7 |
| C6 | Plugins：manifest、权限门、独立进程、市场 | C/A | ✅ 插件运行时/官方包/市场索引 | 官方插件全量签名与升级策略 | W8 |
| C7 | 长期记忆：自动提取、检索、跨会话 | C/A | ✅ `memory/`、`git_memory.py` | 记忆冲突/过期/用户可见编辑 | W9 |
| C8 | 上下文预算、压缩、工具输出裁剪、文件回填 | C/A/O | ✅ `context_budget.py`、compact、rehydrate | SSE/内存预算与长会话压力 | PERF |
| C9 | Rules/Skills 动态上下文注入 | C/A | 🟡 skills 可注入，通用 `!command` 注入未统一 | 安全沙箱内执行、失败降级 | W9 |

## D. 执行、安全与权限

| # | 能力 | 官方出处 | Spark 现状 | 缺口 / DoD | 阶段 |
|---|---|---|---|---|---|
| D1 | 工作区沙箱、网络开关、危险命令拦截 | C/A/O | ✅ `sandbox.py`、`policy.py` | 网络 allowlist 与 DNS 重绑定测试 | W8 |
| D2 | 审批模式与逐工具确认 | C/A/O | ✅ 四档 + allow/prompt/deny | 前端审批解释与批量策略 | — |
| D3 | 设备令牌最小权限、配对、远程解锁 | C/A | ✅ 设备/成员角色门 | 设备吊销与越权回归矩阵 | W7 |
| D4 | 托管策略 / 组织强制配置 | C/O | ❌ | managed config 层、不可被 CLI 覆盖 | W8 |
| D5 | 密钥/凭据池、环境变量清洗 | C/A/O | ✅ key pool + 插件环境清洗 | 钥匙串/OS 凭据后端 | W8 |
| D6 | 审计日志、操作追溯 | C/A/O | ✅ `audit.py` + control authz | 导出/保留策略/防篡改 | W8 |
| D7 | 提示注入防护、untrusted 内容围栏 | C/A/O | ✅ 工具结果 untrusted fence | 红队用例与绕过回归 | W8 |

## E. Git、PR 与协作

| # | 能力 | 官方出处 | Spark 现状 | 缺口 / DoD | 阶段 |
|---|---|---|---|---|---|
| E1 | Git status/diff/log/branch/add/commit | C/A/O | ✅ `tools/gitops.py` | push/merge 仍不提供，保持只读边界 | — |
| E2 | PR 元数据/文件/diff/评论/CI 读取 | C/A/O | ✅ `pr.py` + 三平台 mock | 真实 PR 三平台读取证据 | W5 |
| E3 | PR review brief 与评论发布 | C/A/O | 🟡 `post_review` + `publish --confirm` 已有，真实写操作未验 | 真实 PR 发布 + 失败回滚 + 审计 | W5 |
| E4 | 创建分支/提交/PR | C/A/O | 🟡 分支/commit 有；`spark pr create` + 15 项测试已落，本机三平台无 write token | 真实 token 下创建/权限/失败回滚证据 | W5 ⛔ token |
| E5 | GitHub Actions / CI 自动 review | C/A/O | ✅ `/spark review` Action + CI 只读 | 真实 Action 运行与权限最小化 | W5 |
| E6 | Slack / Teams / Jira / Linear / Notion 集成 | C/A | ❌ | 先做 webhook + 消息卡片，不复制 OAuth 全家桶 | W7 |
| E7 | 代码托管三平台：GitHub / Gitee / GitCode | C/A/O | ✅ origin 解析 + REST | GitCode/Gitee 写操作真实证据 | W5 |
| E8 | PR 合并、回滚、发布门 | C/A/O | ❌ | 明确不做自动 merge；只做人工确认后的回滚 | W8 |

## F. 云、远程与多端

| # | 能力 | 官方出处 | Spark 现状 | 缺口 / DoD | 阶段 |
|---|---|---|---|---|---|
| F1 | Cloud Agents / Cloud Tasks | C/A/O | ❌ | 任务提交、隔离容器、日志、产物、取消 | W7 ⛔ 云环境 |
| F2 | 远程控制：手机/浏览器接管本机会话 | C/A | 🟡 PWA + 配对码 + 设备令牌 | SSE 流式恢复、断线重连、权限提示 | W7 |
| F3 | SSE 流式中继（不只 HTTP 请求/响应） | C/A | ❌ | 事件分帧、背压、断线续传、鉴权 | W7 |
| F4 | IM Bot：Slack/Teams/飞书/Telegram 触发任务 | C/A | ❌ | 适配器接口 + 签名校验 + 会话映射 | W7 ⛔ 凭据 |
| F5 | 空闲任务队列与后台执行 | C/A | ✅ `task_queue.py` | 跨设备抢占、租约恢复 | W7 |
| F6 | Self-hosted runner / 自有机器池 | C/A | ❌ | 注册、心跳、任务领取、隔离 | W7 ⛔ 目标机 |
| F7 | 移动端 App / PWA 完整体验 | C/A/O | 🟡 PWA/移动布局已有 | 离线、推送、会话切换、审批 | W9 |
| F8 | 共享会话/转录、团队协作视图 | C/A | 🟡 单文件 HTML 分享 | 权限、过期、敏感信息脱敏 | W9 |

## G. 模型、成本与路由

| # | 能力 | 官方出处 | Spark 现状 | 缺口 / DoD | 阶段 |
|---|---|---|---|---|---|
| G1 | 多 Provider 预设与 OpenAI-compatible | C/A/O | ✅ 8 种 provider | 新模型能力表回归 | — |
| G2 | 模型能力矩阵：工具/effort/结构化/窗口 | C/A/O | ✅ `capabilities.py` + ModelProfile | 能力探测缓存与未知模型保守推断 | — |
| G3 | 任务难度路由、失败升档、会话固定 | C/A/O | ✅ M4 `reasoning.py` + v14 reason | LLM judge/学习型路由后置 | W6 |
| G4 | 成本台账、预算上限、按档案统计 | C/A/O | ✅ `token_usage`/cost ledger | 实时预算中断与告警 | W8 |
| G5 | Key pool、fallback、429/超时切换 | C/A/O | ✅ key pool + fallback | 429/超时升档与熔断策略 | W6 |
| G6 | Prompt caching / 缓存计费 | C/A/O | 🟡 Anthropic 原生 + cached tokens 回传 | 统一缓存命中指标与成本面板 | PERF |

## H. 企业、可观测与质量

| # | 能力 | 官方出处 | Spark 现状 | 缺口 / DoD | 阶段 |
|---|---|---|---|---|---|
| H1 | 账号、角色、RBAC、会话所有权 | C/A/O | ✅ 账号体系 + 角色门 + owner | 组织/团队层级 | W8 |
| H2 | SSO / SCIM / 多租户 | C/A/O | ❌ | OIDC/SAML、SCIM、租户隔离 | W8 ⛔ 企业环境 |
| H3 | 用量分析、团队分析、审计导出 | C/A/O | 🟡 本地 usage/audit | 聚合、导出、保留策略 | W8 |
| H4 | OpenTelemetry / 运行追踪 | C/A/O | ✅ `otel.py` + spans | SSE/工具/审批全链路指标 | PERF |
| H5 | Eval Runner / 场景基线 | C/A/O | ✅ 12 场景 + CI 门 | 真实 50 任务与回归趋势 | W8 ⛔ 模型预算 |
| H6 | 自动评审 / Bugbot / 安全扫描 | C/O | 🟡 PR review + 自动审查降级 | 持续扫描、规则库、修复建议 | W8 |

## I. 前端、国际化与交付

| # | 能力 | 官方出处 | Spark 现状 | 缺口 / DoD | 阶段 |
|---|---|---|---|---|---|
| I1 | 中文 / 英文 | C/A/O | ✅ i18n 735 keys | 文案一致性与新 key 门禁 | — |
| I2 | 日语 / 西语 | C/A | ❌ | 日语/西语全量 key + 布局回归 | W9 |
| I3 | a11y WCAG A/AA | C/A/O | ✅ axe 亮/暗 0 serious/critical | 键盘全流程与读屏 | W9 |
| I4 | 8 屏 × 2 视口布局回归 | C/A/O | ✅ 布局回归 | 像素基线 | W9 |
| I5 | 性能预算：CLI / 首屏 / API | C/A/O | ✅ p50/p95、gzip、API p95 | SSE 延迟、内存、并发 | PERF |
| I6 | 打包：Linux / macOS / Windows | C/A/O | 🟡 Linux PyInstaller 已冒烟 | macOS/Windows 构建矩阵 | PKG ⛔ 构建机 |
| I7 | 代码签名 / 公证 | C/A/O | ❌ | 证书、签名、验证 | PKG ⛔ 证书 |
| I8 | SBOM / provenance / 哈希校验 | C/A/O | ✅ `spark sbom` + release 资产 | 三平台产物一致性 | PKG |
| I9 | Canary / 灰度 / 升级 / 回滚演练 | C/A/O | 🟡 `update --channel canary` 已有 | 百分比灰度、升级/回滚演练 | OPS ⛔ 环境 |

## 收口顺序

1. **W5**：先关 PR 真实写操作与三平台读取，浏览器工具已稳定。
2. **W6**：真实模型跑通子 Agent / Workflow / 并发 / 成本上限。
3. **W7**：SSE 中继、IM 适配器、云 runner 接口；无凭据项标 `⛔`。
4. **W8**：50 任务评测执行器、托管策略、审计导出、签名/灰度接口。
5. **W9**：日语/西语、像素基线、移动端与分享权限。
6. **PERF/PKG/OPS**：SSE/内存预算、三平台打包、升级/回滚；证书/构建机缺失项保持 `⛔`。

## 完成定义

一个能力项只有同时满足以下四条才能从 `🟡/❌` 改为 `✅`：

1. 有明确契约和至少一个真实调用方；
2. 有单元/契约测试，关键链路有端到端测试；
3. 有可观测指标或审计记录；
4. 有回滚/降级路径，且不依赖未提供的凭据或环境。

`⛔` 项不进入“已完成”统计；只进入“代码完成、验收阻塞”清单，避免把模拟结果冒充上线证据。
