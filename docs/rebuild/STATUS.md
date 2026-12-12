# 当前状态（2026-12-12）

## 0. 当前发布线：1.5.46

1.5.46 补齐记忆层的可逆治理：`MemoryStore.restore()` 与 `/api/memory` 的 `archive` / `restore` 动作落地；设置页记忆条目默认只显示启用项，归档后自动展开“已归档”，可恢复或彻底删除。`archive` / `restore` 都走乐观锁版本校验，返回真实 `changed`，不把“点过”当“改成功”。验收见 [`docs/mvp/VERIFICATION-1.5.46.md`](../mvp/VERIFICATION-1.5.46.md)。

## 0.1 上一发布线：1.5.45

1.5.45 把空态快捷能力恢复成四个真实入口：代码生成与重构、长程记忆、沙箱安全执行、检查点回滚，全部接真实动作；手机端按 2×2 排列，36px 触控高度，不再有装饰性死按钮。它承接 1.5.44 的修复：`platformPage` 不再读写 `spark-page`，刷新永远回到对话；「我的」返回显示「← 对话」，`全部设置` 从模型页打开。验收见 [`docs/mvp/VERIFICATION-1.5.45.md`](../mvp/VERIFICATION-1.5.45.md)。

## 0.2 历史发布线：1.5.43

1.5.43 做移动端首页体验收口：顶栏改为「会话列表｜标题+模型｜上下文｜新建｜更多」，网页/终端/交付账本收进底部工作台面板；输入区使用短占位，隐藏桌面专用 VIM 与推理强度；空态移除装饰性胶囊。所有保留入口都有真实动作，并在 390px 手机视口逐一点测。生产模型档案也从上架的 `Agents-A1` 切到当前可用的 `glm-5.3-flashx-DR`，实际对话已验证。验收口径见 [`docs/mvp/VERIFICATION-1.5.43.md`](../mvp/VERIFICATION-1.5.43.md)，产品能力总览见 [`docs/FEATURES.md`](../FEATURES.md)。

架构定位仍是“浏览器原生、模块化单体、端口隔离”：`core/graph` 是唯一控制流真相源，`domain` / `ports` 保留边界。1.5.42 的 Team Canvas 只读执行图仍按 HARD-TODO 部分能力计，节点重跑/预算停机/人工接管未做，见 [`docs/roadmap/HARD-TODO/06-team-canvas.md`](../roadmap/HARD-TODO/06-team-canvas.md)。

## 0.3 历史发布线：1.5.42

1.5.42 在 1.5.41 的程序性记忆上补了 Team Canvas v1（只读）：团队账本记录每个成员的工具轨迹，`/api/teams` 汇总工具数，团队面板显示 `Lead → 成员 → 工具` 执行图；失败成员和失败工具标红并保留原始错误。只做只读审计，节点重跑、预算停机和人工接管仍缺。验收见 [`docs/mvp/VERIFICATION-1.5.42.md`](../mvp/VERIFICATION-1.5.42.md)。

## 0.3 历史发布线：1.5.41

1.5.41 补了程序性记忆 v1：只从“工具全部成功 + 显式跑过测试/检查”的成功回合提炼流程卡，按工作区隔离、同触发去重、设置页可开关与删除。准确率评测、人工审核/回滚仍缺。验收见 [`docs/mvp/VERIFICATION-1.5.41.md`](../mvp/VERIFICATION-1.5.41.md)。

## 0.4 历史发布线：1.5.40

1.5.40 补齐记忆按工作区隔离并支持保留期/Web 管理；团队子调用失败时只在“未执行过工具”的前提下安全重试，并把不可用的声明模型降级到父模型；MCP 工具增加每分钟配额、连续失败熔断、冷却与设置页治理字段。验收见 [`docs/mvp/VERIFICATION-1.5.40.md`](../mvp/VERIFICATION-1.5.40.md)。

## 0.5 历史发布线：1.5.14

1.5.14 接回账号/远程配对、图片生成与编辑、密钥托管、18 个 provider 预设，完成 LangGraph 控制流收口与 `spark.app` 退役。历史验收见 [`docs/mvp/VERIFICATION-1.5.14.md`](../mvp/VERIFICATION-1.5.14.md)。

## 0.6 历史发布线：1.4.0 MVP

1.4.0 接回 MCP 服务器管理：设置「系统」组新增 MCP 页，支持列表、新增、删除与 stdio / sse / streamable_http；每个 server 可配只读工具与 allowlist。`/api/config` 返回每 server 的 `connected` 与工具数，设置页显示「已连接 · N 个工具」或「未连接」，并保留启动错误。Registry 浏览恢复，支持官方 registry、Glama 评分、国内可用性与离线样本，stdio / remote 条目一键预填。

验收：MCP / 设置后端 60 passed、产品定位 5 passed、MCP 设置 UI 1 passed、设置页全 tab 渲染与控制点击 3 passed；前端 i18n 537 keys / 510 `t()` 全解析；临时 stdio demo 服务实测 `/api/config` 返回 `mcp_status=[{name:"demo", connected:true, tools:1}]`。截图见 `docs/mvp/screenshots/desktop-mcp-1.4.0.png` / `mobile-mcp-1.4.0.png`，完整记录见 `docs/mvp/VERIFICATION-1.4.0.md`。

### CP-02 完成（2026-12-03）

1.4.0 的三个缺口已补齐：旧 8 个内置精选迁回并扩到 10 个（新增 `time`、`fetch`；CP-03 后 11 个）；MCP 设置变更、server 启动/失败、工具调用/拒绝写入 `spark.audit`；`/api/config` 返回本进程 `mcp_boot` 的 last/p50/p95，`scripts/mcp_cold_start.py` 用全新进程采样跨进程冷启动。空查询不再访问 registry，设置页首屏直接显示精选。开发 VM 上 echo server 5 次冷启动：wall p50/p95 3049/3465ms，bridge 1263/1354ms；腾讯云 2C2G 需另测。测试：Registry/精选/指标 24 passed，MCP 审计/CLI 8 passed，settings 60 passed；前端 539 keys / 512 `t()`。详见 `docs/mvp/VERIFICATION-CP02.md`。

### CP-03 第一版交付（2026-12-03）

CP-03 已接入三块代码智能：`ast_grep` 原生结构化搜索（PATH 上缺二进制时给安装提示，不静默回退 grep）、`serena` 精选（修正新版 REPL 接口与 uvx TLS 后，真实 stdio 握手暴露 21 个工具）、已有 `repomix` 精选。`detect_test_command` 补了 `go.mod` / `Cargo.toml`，Go/Rust 仓库才能被 autopilot 独立验证。

3 个外部仓库用真实 `spark autopilot` 跑“新增文件 + 新增测试”，均 2 轮通过、既有源码零改动：`benbjohnson/clock`（`go test ./...`）、`pallets/itsdangerous`（`python -m pytest -q`，299 passed）、`sindresorhus/p-limit`（`npm run test`，31 tests）。新增 `spark code-intel` 体检，按项目清单列出 ast-grep / Serena / Repomix / 语言服务器缺失项；相关测试 43 passed + 代码智能体检 4 passed，`ruff` 通过。

**未收口**：Serena 的 LSP 符号查询依赖用户环境（本机 pyright 初始化失败、gopls 未装）；Repomix 已验证 CLI 打包（223 文件/3.9MB）和 MCP `pack_codebase` → `read_repomix_output` 端到端。跨文件重构已在 `benbjohnson/clock` 上跑通一次真实 `New → NewClock` 重命名（3 文件、2 轮、go test PASS）。新增 `spark code-intel` 体检，逐项列出这些前置依赖。详见 `docs/mvp/VERIFICATION-CP03.md`。

### CP-04 长任务闭环 v1 完成（2026-12-03）

Turn metrics 增加 `interventions`，`approval_needed` 在 `_run_tool` 包装层计数并随 turn metrics 持久化。新增 21 轮自动续跑测试：`goal_auto_turns=20`，单次请求产生 20 次 `goal_auto_continue`、≥21 次 `turn_end`，每轮 `interventions=0`。检查点回滚与审批挂起恢复复跑通过。测试：slash/Goal 10 passed、回滚+恢复 6 passed、turn metrics 2 passed。详见 `docs/mvp/VERIFICATION-CP04.md`。

### CP-05 跨平台交付 v1 链路验收（2026-12-03）

一键安装与自更新链路已有：`scripts/install.sh` / `install.ps1` 从 Release 取产物、强制 SHA256SUMS、不 sudo；`spark update` 支持 stable/canary、`--check`、`--api-url`、强制 HTTPS 与 SHA256、替换前备份，源码/pip 安装明确拒绝走二进制自更新。崩溃恢复沿用 TurnCheckpointer：审批挂起可同库 resume、正常 turn 清理、丢弃挂起 turn 清理、工作区检查点可回滚。

测试：updater 27 passed、回滚+恢复 6 passed、`install.sh` 语法通过。**边界**：未在真实 Release 产物上跑三平台安装；无代码签名/macOS notarization/Windows Authenticode；详见 `docs/mvp/VERIFICATION-CP05.md`。

### 1.3.0 基线

1.3.0 接回内置浏览器：工作台第四页签、桌面工具菜单与命令面板、手机头部「网页」入口都能打开实时 Playwright 视口。面板与 Agent 工具共享同一个 page；地址栏支持网址与 Bing 搜索，后退/前进/刷新、点击截图坐标、向页面焦点输入文本与回车均转发到后端。截图按 revision 轮询，浏览器启动失败时给出安装提示、「重试」与关闭 worker 接口。

验收：浏览器工具 21 passed、工作台 UI 11 passed、完整 UI 交互 3 passed、路由与定位 64 passed、核心回归 65 passed；前端 i18n 486 keys / 450 `t()` 全解析；桌面 1440×900 打开真实页面并验收点击 `SPARK_BROWSER_CLICK_OK` 与输入 `BROWSER_TYPE_OK`，手机 390×844 全屏网页 sheet 显示同一页。非浏览器全量首轮 1,973 passed、14 skipped、4 failed，4 项均为启用 Playwright 后暴露的 0.x 过期 UI 断言，已按 1.x 界面修正或标注跳过；完整记录与真实 Provider 边界见 `docs/mvp/VERIFICATION-1.3.0.md`。

### 1.2.0 基线

1.2.0 接回内置终端：工作台、桌面菜单、命令面板、Ctrl + 反引号 与手机头部都能打开真实 PTY；xterm.js 通过 SSE 消费字节流，输入与 resize 转发到后端，shell 的 cwd 限制在会话工作区内。PTY 依赖进入核心安装，缺失时显示安装提示与「重开终端」，shell 退出有明确状态。

验收：PTY 后端 10 passed；核心回归 65 passed；全量 1,955 passed、19 skipped、0 failed；真实 Provider Web E2E 2 passed；桌面 1440×900 与手机 390×844 均手工执行命令并回显，截图 `desktop-terminal-1.2.0.png` / `mobile-terminal-1.2.0.png`。详情见 `docs/mvp/VERIFICATION-1.2.0.md`。

### 1.1.1 基线

1.1.1 修正工作区默认值：从 Spark 源码仓库启动 `spark web` / `spark desktop` 时，不再把 Spark 自己的代码交给 Agent，而是切到独立工作区 `~/SparkProjects` 并打印原因；显式 `--workdir` 或 `SPARK_WORKDIR` 仍优先。验收改用独立项目 `~/SparkProjects/notes-app` 重跑真实 Provider，桌面与手机截图同步替换。

验收：工作区单测 4 passed；真实 Provider Web E2E 2 passed；核心回归 65 passed；全量执行 1,945 passed、22 skipped、0 failed；详情见 `docs/mvp/VERIFICATION-1.1.1.md`。

### 1.1.0 基线

1.1.0 把真实 Provider 接回主路径：用外部公网 OpenAI 兼容端点完成 Web 全链路验收，真实模型流式输出、调用 `list_dir`、回填工具结果并给出最终回答，桌面 1440×900 与手机 390×844 均有截图。`tests/test_real_provider_smoke.py` 新增 Web Agent 工具调用用例，设置 `SPARK_REAL_BASE` 后执行。历史验收记录见 `docs/mvp/VERIFICATION-1.1.0.md`。

### 1.0.9 基线

1.0.9 补 Provider 契约与测试基线：新增本地回环 OpenAI 兼容端点测试，覆盖流式文本、usage 尾帧、工具调用参数聚合与 LiteLLM 请求格式；首次引导的“默认 suggest”旧文案同步为全局自动通过。全量测试补齐控制面、办公导出与平台依赖，收集阶段不再有 10 个 import error。另修复 `run_bounded` 在 POSIX 上的超时清理：子进程改为独立会话启动，缺少可选 `psutil` 时不再误杀调用方进程组。

### 1.0.8 基线

1.0.8 只做代码精简与配置整合，不改变用户行为：`workdir_only` 与 `sandbox_mode` 合并为单一沙箱来源；前端删除 60 个无引用 API 函数、28 个孤立类型、1,328 条未引用 i18n 词条和 3 个无导入模块。`api.ts` 1,782 → 713 行，`i18n.ts` 2,320 → 956 行（455 键），主包 344.48KB → 274.89KB。

验收：i18n gate 通过（455 keys aligned、400 个 `t()` 调用）；核心回归 64 passed；设置/审批后端回归 119 passed、3 skipped；桌面 1440×900 复查首屏、模型页、Agent 页无裸 key。版本文件与 README 已同步到 1.0.8。

### 1.0.7 基线

1.0.7 把默认执行权限改为 `full-auto`：所有工具调用直接执行，只有 deny 规则、保护路径和沙箱仍会拦截。Agent 页原来的六档审批模式收成一个“全局自动通过”开关（开=`full-auto`，关=`suggest`）；高级页的审批档案入口与前端 API/文案一并删除，避免重复入口。后端审批档案能力保留给 CLI/ACP。

验收：默认设置下 Mock `create file` 直接落盘、不弹审批；关闭开关后同一操作重新出现审批卡。桌面 1440×900 与手机 390×844 均验证。61 项相关测试通过。

### 1.0.6 基线

1.0.6 只改文档：中英文 README 对齐 1.0 MVP，不再宣传已移除的浏览器/终端/MCP/Skills/队列/回放/多模型档案/远程配对；快速开始改为 `uv sync` + `uv run spark init` + `uv run spark web`。

### 1.0.5 基线

1.0.5 把 MVP 的关键链路补成可演示的闭环：Mock provider 现在能发起 `write_file`，浏览器里走通“写文件 → 中风险审批卡 → 允许本次 → 实际落盘 → 工作台变更出现新文件”。验收截图与命令见 `docs/mvp/VERIFICATION-1.0.5.md`。所有回答仍明确标注 Mock，不代表真实模型能力。

### 1.0.4 基线

1.0.4 把设置面继续压到“单端点模型 + 核心上下文/权限/体检”：模型页删掉本地模型目录、成本与缓存、韧性 Key/回退模型/小模型、模型档案；高级页删掉 replay/updater，并补上上下文管理。设置 chunk 48.63KB（gzip 11.66KB），构建模块 383。ContextMeter 现在能直接落到“高级 → 上下文管理”。

### 1.0.3 基线

1.0.3 删掉了 Turn 回放：`ReplayModal`、命令面板回放入口、`replayOpen/openReplay/closeReplay` 状态全部移除；检查点回滚保留。命令面板现在只有设置、检查点回滚、导出、分享、文件查看器、主题/语言与会话切换。`RemoteUnlock` 暂留为认证失败兜底。

### 1.0.2 基线

1.0.2 清掉了右侧工作台的最后一层旧实现：`RightPanel.tsx` 从 668 行降到约 320 行，run/web/trace/tasks 四个分支删除；Terminal、ExecutionGraph、WorkbenchPanel 及 11 个无引用设置组件已从源码删除。构建模块 552 → 386，主包 375.69KB → 348.37KB，Terminal/ExecutionGraph chunk 不再产出。手机 390×844 与桌面 1440×900 的文件树、预览、变更 diff 均已浏览器验证。

### 1.0.1 基线

1.0.1 在 1.0.0 上删除了设置页的旧实现：`SettingsModal.tsx` 从 2,649 行降到约 1,700 行，设置 chunk 从 163.85KB 降到 65.52KB，构建模块从 564 降到 552。记忆/MCP/Skills/Prompts/插件/知识库/Wiki/项目上下文/自动化/远程/队列/调试的旧分支与 import 已删除；环境体检移入系统 → 高级。

### 1.0.0 基线

`mvp/1.0` 分支已把版本抬到 `1.0.0`，旧 0.x 不再作为发布线。

| 项 | 状态 |
|---|---|
| 对话第一界面 | 通过；Mock 流式回复、会话新建/切换/刷新恢复均可用 |
| Agent 工具调用 | 通过；`list files` 实际发起 `list_dir .` 并回填结果 |
| 审批与检查点后端 | 通过；`test_web_sse` 审批等待 + `test_checkpoints` 共 12 项回归 |
| 手机布局 | 通过；390×844 首屏与输入区正常 |
| 桌面布局 | 通过；1440×900 会话侧栏 + 对话主区 + 文件/变更工作台 |
| 设置面 | 收敛为模型/外观/系统三组六页；Agent 去掉 Goal 续跑、队列、浏览器面板 |
| 平台面 | `chat | profile`；设备页删除，侧栏入口改为“我的/设置” |
| 顶部工具 | 只留文件、Fork、导出、分享；浏览器/执行图/终端入口移除 |
| 构建 | `npm run build` 通过；i18n 455 key / 400 `t()`；主包 274.89KB |
| 版本测试 | 1.1.1；工作区默认 4 项 + 真实 Provider E2E 2 项 + 核心 65 项通过；全量回归见验收记录 |

验收详情见 `docs/mvp/VERIFICATION-1.0.0.md`。

### 1.0.5 仍保留但无入口的旧实现

- `App` 的 RemoteUnlock 认证兜底；Checkpoint 是 MVP 安全能力，保留。
- 后端审批档案（多档案 + 工具白名单）保留给 CLI/ACP；1.0.7 已删除前端入口与 API，不再和 Agent 页“全局自动通过”重复。
- 模型页仍列 provider 预设与 Ollama/本地 GGUF 选项，但不再有本地模型下载/档案管理。

这些不是 1.0.0 的功能承诺，按 `docs/rebuild/VERSIONING.md` 在后续 patch/minor 中逐块删除或重接。

## 1. 已完成的前序清理

| 项 | 结果 | 证据 |
|---|---|---|
| 服务器下线 | Spark 的 `spark-web` / `spark-web-dev` / `spark-token.timer` 已 inactive/disabled；8080/5173/8088 已释放；Nginx 只留 `xingji` | 不重新部署；交接私钥按用户要求保留 |
| VSCode 扩展 | 整个 `vscode-spark/`、`scripts/verify_vscode.py`、版本锁测试删除 | commit `4cfa13f` |
| 死前端 | `MobileShell.tsx`、`BrowserModal.tsx`、`FileViewer.tsx`、`api/schema.ts`、Orval/OpenAPI 快照删除 | commit `4cfa13f` |
| GitHub 自动化 | 全部 `.github/workflows/*` 与 `dependabot.yml` 删除 | commit `4cfa13f` |
| 许可证 | MIT → PolyForm Noncommercial 1.0.0；新增商业授权说明与第三方许可证清单 | commit `d37caa3` |
| GPL 依赖 | `extract-msg` 从默认 `office` extra、代码路径、测试、spec、lock 移除 | commit `d37caa3` |
| Go 网关 | `spike/gateway` → `services/gateway`；`go test ./...` 通过 | commit `d2ee830` |
| 分层文档 | L0-L9、逐模块映射、语言矩阵、积木重建顺序、严格评审 | commit `c51599c` |

## 2. 已做与未做

- **2026-12-09 已部署**：生产 `https://spark.badhope.top/`，HTTPS、管理员登录、模型端到端聊天通过；证据见 `docs/mvp/VERIFICATION-1.5.14.md`。
- **没有切 nginx**。Go 网关只是代码候选；没有 `X-Spark-Token` 透传验证前不能切。
- **Rust 代码主干已存在**（`crates/exec`、`crates/index`），但当前开发机无 `cargo`，`cargo test --workspace` 13 passed 是 2026-12-04 的历史记录，未复验；默认 `exec_backend=python`。
- **没有硬拆巨型文件**。`SettingsModal.tsx` 与 `cli.py`/`store.py` 仍大；先冻结契约再拆。
- **没有恢复自动部署/自动合并/镜像**。

## 3. 保留的边界

- **核心测试保留**：删的是 VSCode/旧表面测试与发布流水线，不是核心回归测试。
- **产品内置定时任务保留**：它是产品功能，不是 GitHub/发布自动化。
- **桌面壳保留为可选**：`pywebview[qt]` 会拉 PyQt6（GPL），不进入默认商业发行物。

## 4. 语言结论

| 部分 | 结论 |
|---|---|
| Agent 内核 / Provider / 工具语义 / 提示词 / CLI/TUI | **Python 保留** |
| HTTP 边缘 / SSE / 鉴权 / 限流 / 静态 | **Go**，先在 `services/gateway` 做影子 |
| 会话 / 队列 / 租约 / 设备 / 配额 / 审计 | **Go + Postgres**，第二阶段 |
| PTY / 沙箱执行 / diff / 原子写 | **Rust 候选**，先工具链与等价测试 |
| 代码索引 / 符号图 | **Rust 候选**，先 profile |
| 前端 | **TypeScript 保留**，换成熟组件库/表单/i18n，不换框架 |
| 数据库 | 本地 SQLite、平台 Postgres；统一 SQLAlchemy/Alembic |

迁移判据：p95/内存/并发/安全边界至少一项 ≥30%，且有一键回退；否则留 Python。

## 5. 下一步

1. **商业 Provider 账号/原生协议**：用真实配额与计费账号验收；原生 Anthropic/OpenAI/Gemini/Azure/Bedrock 预设尚未做 E2E。
2. **完整高级切片（1.2.0 minor）**：按 `VERSIONING.md` 一次接回一块，带入口、失败态、回退和测试，不恢复半成品隐藏页。
3. **镜像同步**：GitHub `badhope` 已可用；Gitee、GitCode 仍需写入凭据。生产已部署在 `https://spark.badhope.top/`（见 `docs/mvp/VERIFICATION-1.5.14.md`）；旧“服务器保持下线”的结论已过期。

## 6. 关键文件

- `docs/mvp/SCOPE.md` — MVP P0 范围
- `docs/mvp/VERIFICATION-1.0.0.md` — 1.0.0 验收
- `docs/rebuild/VERSIONING.md` — 三档版本规则
- `docs/architecture/LAYERS.md` — L0-L9 分层
- `docs/architecture/MODULE_MAP.md` — 逐模块落点
- `docs/architecture/LANGUAGE_MATRIX.md` — 迁移判据
- `docs/rebuild/BUILD_ORDER.md` — 积木顺序
- `docs/legal/THIRD_PARTY_LICENSES.md` — 依赖许可证
