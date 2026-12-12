# Changelog

本项目从 `1.0.0` 起按“大版本换层、小版本加能力、补丁修行为”推进。
旧的 `0.x` 记录归档在 [`docs/archive/CHANGELOG-0.x.md`](docs/archive/CHANGELOG-0.x.md)，不再作为当前发布线。

## [1.5.49] - 2026-12-12

### Fixed

- 修复 `?panel=files` 等工作台深链打开后又被壳层挂载副作用关掉：`PlatformShell` 现在只在进入设置页时收起右侧工作台，不再无条件清理深链状态。
- 工作台 10 个 tab 从被压成“文/件”竖排单字改为 5 列 × 2 行网格，保留图标和标签，补 `role="tab"` / `aria-selected`；激活态改用 accent 色，和 hover 区分。
- 单用户模式下“我的”页不再显示原始错误 `accounts are not enabled`，也不再展示不可用的修改密码、账号管理、退出登录，改为明确提示“单用户模式，当前无需登录”。
- 设置配置加载失败不再永久转圈：加载中显示“加载中…”，失败显示错误原因和关闭按钮。
- 命令面板/检查点弹窗在认证完成后预取，首次打开不再短暂显示 Loading 小卡片；加载文案走 `common.loading` 本地化。

### Tests

- 新增 `tests/test_ui_surface_matrix.py`：覆盖首次引导、登录错误态、我的页、快捷键、命令面板、工具菜单 8 个工作台入口、Markdown/HTML 下载、移动端 3 个入口、会话行菜单/重命名、检查点深链、`?panel=files/settings/palette` 深链、工作台 tab 可读性、单用户个人页、设置加载失败态。
- `tests/test_ui_button_inventory.py`：首页 + 设置全部 tab + 工作台全部 tab 的 300+ 可见控件清单、可访问名称、尺寸、挂载期页面错误门禁。
- 完整 UI 组合（自动化真实浏览器）：**51 passed in 498.48s**（1.5.49 构建）。最终构建仅清理未使用 CSS 后，定向复验 **11 passed in 99.47s**。

## [1.5.48] - 2026-12-12

### Fixed

- 修复「扫描到模型但切不过去」：`/api/settings` 保存新的 provider / base_url / model 时，除清空 `cfg.active_profile_id` 外，同步解除**当前会话**的 `model_profile_id` 与 runtime 绑定，并更新会话列表里的模型名。此前保存返回 200，但 `_loop_cfg_for_runtime` 仍按旧档案重建私有配置，下一轮继续用旧模型；现在直连表单保存后立即生效，其他会话的显式档案绑定不受影响。保存事务失败时会把绑定一起回滚。
- 扫描结果不再只塞进原生 `<datalist>`：模型页新增 `model-discovered-select` 下拉，移动端可直接点选扫描到的模型并看到上下文长度；选中后按底部「保存设置」生效。原生 datalist 保留作为手动输入辅助。
- 模型档案「应用到当前会话」不再被未保存的直连编辑死锁：有未保存修改时弹出确认，确认后丢弃表单修改并切换档案，不再只显示一条无法继续操作的提示。

### Tests

- 新增 `test_settings_direct_model_save_unbinds_current_session_profile`：绑定档案的会话保存新模型后，会话行、runtime 与 status 都切到新模型。
- 新增 `test_scanned_models_are_visible_and_selectable_on_mobile`：390px 下扫描结果下拉真实出现，选中后模型输入框同步更新。
- 设置/模型后端组：107 passed；模型设置 UI 组：3 passed；最终全量 2334 passed, 18 skipped（15:24）。

## [1.5.47] - 2026-12-12

### Changed

- 前端弹窗统一到原生 `<dialog>`：新增 `Modal.tsx`（`createPortal` + `showModal` + `cancel` + top layer），迁移 ConfirmDialog、ShortcutsHelp、Onboarding、QuestionCard、ContextMeter、CheckpointModal、McpRegistryModal、SettingsModal、SessionRenameDialog、CommandPalette 和移动端工具抽屉；删除 `focusTrap.ts` 与 `useGlobalFocusTrap`，嵌套弹窗不再按一次 Esc 关两层。
- `DiffView` 的 unified diff 解析改 `parse-diff@0.14.0`，保留原有渲染、行号与 `looksLikeDiff`；命令面板改 `cmdk@^1.1.1`，保留 Spark 的命令注册表；通知层改 `sonner@^2.0.8`，`pushToast` 保留原有 i18n key 调用方式；通用图标改 `lucide-react@^0.545.0`，品牌 `IconSpark` 保留自有渐变绘制。
- 设置页增加按登录用户隔离的配置缓存，并在 App 启动后预取 `/api/config`：首次打开也先渲染真实面板，再后台刷新；不同用户不串配置。Toast 宿主改为 manual popover，全屏原生 `<dialog>` 打开时通知仍在 top layer，不再被弹窗盖住。
- A2A server 从手写 JSON-RPC/TaskStore/SSE 迁到官方 `a2a-sdk 1.4.1` + Starlette/uvicorn：v1.0 `SendMessage` / `SendStreamingMessage` / `GetTask` 为主路径，同一端点保留 v0.3 `message/send` / `message/stream` / `tasks/get` 兼容；`/.well-known/agent-card.json` 返回 v1.0 卡，`/agent.json` 保留旧卡。`a2a-sdk` 作为 optional extra。
- `docs/roadmap/FRAMEWORK-REUSE-AUDIT-2026-12-12.md`、`docs/architecture/LAYERS.md`、`docs/FEATURES.md` 与 `docs/roadmap/HARD-TODO/09-web-framework-and-openapi.md` 同步到 1.5.47 口径；Web 框架/OpenAPI 生成客户端仍列为硬边界，不冒充完成。

### Tests

- `npm run build` 通过；i18n 门禁 `1150 keys aligned, 1076 t() calls resolved`；`npm run lint` 通过。
- 真实浏览器 `tests/test_ui_browser.py`：**24 passed**（设置全部 tab、MCP 注册表嵌套 Escape、命令面板、移动设置全屏/tab、四个空态快捷入口）。
- `sonner` 真实触发：重置界面后 `[data-sonner-toaster]` 出现，文案为“界面已恢复默认”。
- A2A 定向：12 passed；全量 Python：**2332 passed, 18 skipped**（15:17，含 UI 全交互/浏览器/a11y）。
- 包体：主包约 `143.61 kB gzip`（迁移前 `132.70 kB`）；`CommandPalette` 懒加载 chunk 约 `58.02 kB / gzip 19.95 kB`。

## [1.5.46] - 2026-12-12

### Added

- 记忆条目可逆治理：新增 `MemoryStore.restore()` 与 `/api/memory` 的 `archive` / `restore` 动作；归档不删除原始内容，恢复后重新参与检索。
- 设置页记忆列表默认只显示启用项；归档后自动展开「已归档」，可恢复或彻底删除。`archive` / `restore` 返回真实 `changed`，重复操作会明确提示“已是归档/启用状态”。

### Tests

- 存储层：`archive` → `restore` 版本递增、重复恢复返回 `False`。
- HTTP 路由：`add` → `archive` → 列表状态 `archived` → `restore` → 状态 `active` → `delete`。
- 浏览器：390px 真实点选「记忆 → 归档 → 恢复」，归档徽章出现后消失。
- 定向：记忆相关 53 passed。

## [1.5.45] - 2026-12-12

### Added

- 手机与桌面空态恢复四个真实快捷入口：代码生成与重构、长程记忆、沙箱安全执行、检查点回滚。它们分别填入代码提示词、打开记忆设置、打开权限/沙箱设置、打开检查点回滚弹窗，不再有“看着能点、实际没动作”的装饰胶囊。
- 手机端使用 2×2 排列，触控高度 36px；桌面端收成一行居中，避免占掉首屏。

### Tests

- 新增真实浏览器回归：四个快捷入口依次打开对应设置/弹窗，代码入口会把提示词写进输入框。
- 静态不变量保留“无 `empty.feature` 装饰胶囊”，并检查四个真实动作 key 存在。
- 定向：`tests/test_ui_browser.py` + `tests/test_frontend_invariants.py` 19 passed。

## [1.5.44] - 2026-12-12

### Fixed

- 刷新或重新打开站点不再落回「我的/设置」：`platformPage` 不再读取旧的 `localStorage["spark-page"]`，对话是唯一默认首页；进入「我的」也不会再被持久化成下次启动页。
- 手机「我的」页返回按钮显示可见的「← 对话」，不再只有一枚容易忽略的箭头。
- 「我的 → 全部设置」改为打开常规「模型」页，不再直接落到「高级与诊断」；设置页内的「浅色/深色」文案与「我的」页统一。

### Tests

- 新增真实浏览器回归：预先写入 `spark-page=profile` 后刷新仍进入对话；手机设置在 390px 下可切换「外观」并实际切换明暗主题。
- 定向：`tests/test_frontend_invariants.py` 18 passed；移动端 2 个新回归通过。
- 全量：**2339 passed, 17 skipped**。

## [1.5.43] - 2026-12-12

### Changed

- 移动端首页对齐豆包式简洁结构：顶栏改为「会话列表｜标题+模型｜上下文｜新建｜更多」，网页、终端、交付账本收进可关闭的底部「工作台」面板，每个入口都有真实动作，不再保留占位图标。
- 移动端输入区精简：短占位「发消息给 Spark…」，隐藏桌面专用的 VIM 与推理强度选择；保留附件、语音、联网搜索、审批模式和发送。
- 空态移除装饰性能力胶囊；建议卡仍可点击填入提示词。上下文环在手机显示紧凑环 + 百分比，点击仍打开完整明细。
- 手机端隐藏「调用回执 / 主模型直连」直连状态条，只有发生降级时才显示，避免模型名在顶栏与提示条重复。

### Fixed

- 生产模型档案从已下架的 `Agents-A1` 切换到当前可用的 `glm-5.3-flashx-DR`；探活返回 `SPARK_OK`，生产实际对话返回「Spark 已上线」。这是生产配置修复，不改变默认模型目录。
- 移动端时刻变化的上下文环改为紧凑布局，避免把标题挤压成 0 宽。

### Tests

- 新增移动端前端不变量：更多面板入口、紧凑输入区、上下文百分比、空态无装饰按钮。
- 定向：`tests/test_frontend_invariants.py` 18 passed；4 个真实浏览器移动用例 4 passed；`tests/test_ui_i18n.py` 通过；构建 i18n **1133 keys / 1065 `t()`**。
- 全量：**2337 passed, 17 skipped**。

## [1.5.42] - 2026-12-12

### Added

- Team Canvas v1（只读）：团队账本为每个成员记录工具轨迹（工具名 + 成功/失败，最多 50 条/成员）；`/api/teams` 汇总 `tool_count` / `failed_tool_count`。
- 团队面板新增 Lead → 成员 → 工具的执行图：Lead 卡片、成员节点、工具徽标；失败成员与失败工具标红并保留原始错误，成员摘要/用量仍可在下方查看。
- 执行图明确标注“只读”，不把节点重跑伪装成已支持；单节点重跑、预算停机和人工接管仍在 `docs/roadmap/HARD-TODO/06-team-canvas.md`。

### Tests

- `tests/test_teams.py` 新增成员级工具轨迹采集/50 条上限测试，并断言账本保存 `tools`。
- `tests/test_routes_sweep.py` 的团队账本 API 用例新增 `tool_count` / `failed_tool_count` 断言。
- 定向回归：`test_teams.py` + 团队 API 用例 16 passed；前端 1134 keys / 1066 `t()`。

## [1.5.41] - 2026-12-12

### Added

- 程序性记忆 v1：只从“回合成功、工具全部成功、至少一次写操作、至少一次显式测试/检查”的回合提炼流程卡，内容为 `触发 → 步骤 → 验证 → 证据`；按工作区隔离，按触发第一行去重，最多 5 步并压到 400 字符。
- `MemoryConfig.procedure_enabled`（默认开启）控制是否捕获；设置页新增“程序性记忆”开关，记忆类型下拉新增“流程卡”，可单条删除。
- 检索时优先注入最多 2 条流程卡，再补其他记忆；`procedure_enabled=false` 时既不捕获也不注入。
- 聊天事件接入结构化 `tool_trace`（工具名、参数、成功/失败），`_spawn_memory_recorder` 同时传 `turn_ok`，真实回合可自动生成流程卡。

### Tests

- 新增 `tests/test_procedural_memory.py`：成功回合生成、`record_turn` 接入、失败/未验证/只读+测试跳过、同触发去重、工作区隔离与检索注入、动作/验证判定、开关关闭、自动抽取关闭时仍可单独捕获、TOML 持久化。
- 定向回归：记忆/作用域/设置/配置/MCP 共 39 passed。
- 全量 `PYTHONPATH=src python -m pytest -q` → **2333 passed, 17 skipped**；前端 1128 keys / 1059 `t()`。

### Boundary

- 本版只固化“显式验证通过”的流程，不把没有测试/检查的回合写成规则；准确率评测、人工审核/回滚和“错误流程一键废弃”仍需评测集与产品入口，继续留在 `docs/roadmap/HARD-TODO/05-procedural-memory.md`，不按大厂级完整能力计。

## [1.5.40] - 2026-12-12

### Added

- 记忆层按工作区隔离：`workspace_scope(workdir)` 用真实路径哈希生成稳定作用域，检索只注入“当前工作区 + global”，同名的不同目录不再串库；旧库无 `scope` 的记录迁移为 `global`。
- 记忆保留期：`MemoryConfig.retention_days`（默认 180，0 = 不按时间淘汰），容量清理支持按 scope 与 stale 天数；设置页新增记忆条目管理（列表、添加、删除、类型、重要度、作用域）。
- 团队子调用安全重试：只在子代理“未执行过工具”时重试；声明模型返回 `model_not_found/model_unavailable/provider_not_found` 时切到父模型再跑一次；已执行工具、取消、预算、上下文超长与重复循环不重试，避免重复副作用。账本记录 `retry` / `retries_by_index` / `member_retry`，Web 子任务卡显示重试徽标。
- MCP 工具治理：每个 server 支持 `max_calls_per_minute`（默认 120，0 = 不限）、`failure_threshold`（默认 5）、`cooldown_sec`（默认 30）；滑动窗口配额、连续失败熔断、冷却后半开恢复；`mcp_status.runtime` 暴露调用/失败/拒绝/熔断剩余秒数，设置页可编辑并显示熔断状态。

### Changed

- `/api/memory` 支持 `scope=all|current|current+global|global`，返回 `current_scope` / `global_scope`；`POST /api/memory` 的 `add` 支持 `scope=current|global`。
- `docs/rebuild/STATUS.md`、`docs/FEATURES.md`、`docs/competitive-comparison.md` 去掉 1.5.14、VS Code 已移除、MIT 许可、团队编排 ❌ 等过期口径；审计与 HARD-TODO 标注 1.5.40 已补/未补边界。

### Tests

- 新增 `tests/test_memory_scope.py`（作用域稳定、跨工作区隔离、检索注入、旧数据迁移、保留期）。
- 新增 `tests/test_team_retry.py`（模型不存在降级父模型、已执行工具不重试）。
- 新增 `tests/test_mcp_governance.py`（每分钟配额、连续失败熔断、成功重置）。
- 全量 `PYTHONPATH=src python -m pytest -q` → **2324 passed, 17 skipped**；前端构建 1125 keys / 1055 `t()`；生产验收见 `docs/mvp/VERIFICATION-1.5.40.md`。

## [1.5.39] - 2026-12-11

### Added

- 新增 `evals/long_tasks/parallel-dual/`：两个互不依赖的包（`src/alpha/finance.py`、`src/beta/text.py`）和 4 条初始失败测试，用于验证 `team(mode=parallel)` 的双 implementer 路径；夹具自带 `pytest pythonpath=src`，避免模型为跑测试去改 `pyproject.toml`。
- `run_team_eval.py` 的 parallel 提示词改为两名 `implementer` 分工，不再塞 verifier 假装验收；矩阵 runner 把 `team` 子调用错误原样记入报告，不把主回合碰巧跑绿当成团队成功。
- 新增 `scripts/build_team_matrix_scorecard.py`：把多份 `matrix.json` 合并成一张可审计矩阵卡，保留每个单元的状态、成员、改动文件、token 与失败分类。
- 新增 `scripts/check_eval_gate.py`：只读分数卡，拒绝空卡、pass@1 低于阈值、缺少 team task 或 recovery 样本；退出码可直接接 CI。
- 新增内置 `team-matrix-20261211`：GLM-5.1 + GPT-5.6 Terra × sequential/parallel，**7/8**；GLM-5.1 四条全过，GPT-5.6 Terra sequential 为 shop/textcase 通过、ledger 的团队子调用被 provider 返回模型不存在，parallel 通过。
- `docs/mvp/EVAL-GATE.md` 记录门禁命令、接入方式和边界；`docs/mvp/PHASE3-CLOSE-2026-12-11.md` 记录 VS Code 扩展按可选入口收口，真实 GUI 验收未做。

### Fixed

- `parallel-dual` 补齐 pytest 路径配置；此前模型会额外修改 `pyproject.toml` 才能让测试导入，导致范围泄漏。
- `run_team_matrix.py` 默认夹具加入 `parallel-dual`。

### Tests

- `tests/test_team_eval.py` 5 项通过；新增矩阵聚合与门禁测试。
- `ruff check` 新增脚本通过。
- 前端 `check:i18n`、`tsc -b`、`vite build` 与全量非 UI 测试见 `docs/mvp/VERIFICATION-1.5.39.md`。

## [1.5.38] - 2026-12-11

### Added

- 新增 `scripts/run_team_eval.py`：真实模型 + `team` 工具的单任务评测，注入 `implementer` / `verifier`，记录 team_id、成员状态、工具数、改动文件、独立 pytest 和团队 usage。
- 新增 `scripts/run_team_matrix.py`：按配置/模式/夹具循环，保留失败单元并汇总 pass@1；`scripts/build_team_scorecard.py` 把真实报告聚合成评测卡。
- 新增内置 `team-pilot-agents-a1-20261211` 分数卡：3 个独立夹具、真实 `Agents-A1`、sequential 团队，**pass@1 = 3/3**，总输入 token 192,709、输出 3,350。
- 证据中心自动显示该团队卡；原始报告与 `run.ndjson` 保存在 `docs/mvp/artifacts/team-eval/`。

### Fixed

- 首次 shop 团队运行因 runner 把所有测试文件改动都判失败，与任务“补必要回归测试”冲突；新增 `--allow-test-changes` 并修正提示词，原始误判报告保留为证据。

### Tests

- `tests/test_team_eval.py`：事件解析、team prompt、矩阵聚合。
- 前端 `check:i18n`、`tsc -b`、`vite build` 通过。
- 全量非 UI 与生产验证见 `docs/mvp/VERIFICATION-1.5.38.md`。

## [1.5.37] - 2026-12-11

### Added

- 新增只读评测分数卡 API：`GET /api/evals` 列表、`GET /api/evals?id=<id>` 详情；内置 3 个真实长任务 + kill -9 恢复的分数卡，用户可在 `.spark/evals` 覆盖。
- 分数卡记录 pass@1、逐任务工具调用/改动文件/耗时/token、人工介入、失败分类和恢复证据；不把 Mock 结果或重试后通过算作模型能力。
- 右侧工作台新增“证据”页：评测卡表格 + 当前会话轨迹回放；轨迹展示 prompt、usage、工具参数/结果、审批、错误与最终文本。
- 新增 `scripts/build_eval_scorecard.py`，从 `run_autopilot_bench.py` 的 `report.json` 可重复生成分数卡。

### Tests

- `tests/test_routes_sweep.py::test_eval_scorecard_view_http`：列表、详情、pass@1、恢复证据、坏文件跳过、非法/缺失 id。
- 前端 `check:i18n` 1093 keys、`tsc -b`、`vite build` 通过。
- 非 UI 全量：2138 passed、17 skipped、171 deselected，715.90s；生产验证见 `docs/mvp/VERIFICATION-1.5.37.md`。

## [1.5.36] - 2026-12-11

### Added

- 新增只读团队账本 API：`GET /api/teams` 列表投影、`GET /api/teams?id=<team_id>` 详情；team_id 只接受 12 位小写十六进制，拒绝路径穿越。
- 列表状态由成员 `ok` 推导为 `ok` / `partial` / `failed` / `unknown`，并汇总成员 usage；非规范文件名和损坏 JSON 跳过，不把列表打成 500。
- 右侧工作台新增“团队”页：状态、goal、模式、成员成功数、个人摘要/错误/用量与折叠的 shared_context；10 秒刷新。

### Tests

- `tests/test_routes_sweep.py::test_team_ledger_view_http`：列表、详情、部分成功、usage 合计、损坏账本跳过、路径穿越 400、缺失 404。
- `tests/test_teams.py + tests/test_routes_sweep.py` 79 passed；前端 `check:i18n` 1060 keys、`tsc -b`、`vite build` 通过。
- 非 UI 全量：2137 passed、17 skipped、171 deselected，605.11s；生产验证见 `docs/mvp/VERIFICATION-1.5.36.md`。

## [1.5.35] - 2026-12-11

### Added

- 新增 `team` 工具：2–4 名声明式专家围绕一个 goal 协作，主 Agent 作为 lead；`parallel` 默认，`sequential` 把前一名成员的摘要交给下一名，用于表达依赖。
- 新增 `src/spark/teams.py` 与 `src/spark/core/team_runner.py`：参数校验、成员 prompt、逐成员 usage、原子写 `.spark/teams/<team_id>.json` 账本；未知 agent、越界人数、路径穿越直接拒绝。
- 新增 `team_start` / `team_end` 事件；`subtask_*` 事件带 `team_id`，Web 端团队卡按成员展示摘要和失败状态。

### Tests

- `tests/test_teams.py` 14 项；定向 `teams + declsubagent + polish + capabilities` 83 passed。
- 真实模型冒烟：`qwen3.8-max` / `sequential` / `writer` + `checker`，`team` 工具 `ok=true`，checker 独立确认文件内容；团队 usage 合计 19,891 input / 478 output tokens。
- 非 UI 全量：2136 passed、17 skipped、171 deselected，692.25s；生产 `/api/status` 与 `/api/capabilities` 已回到 `1.5.35` / `team`。

## [1.5.34] - 2026-12-11

### Added

- 新增只读 Autopilot 运行视图：`GET /api/autopilot[?id=]` 投影 `.spark/autopilot/*.json`，右侧工作台增加“自动”页，展示阶段、轮次、测试门、成本、进程在线与最近轮次；运行 ID 只接受目录内文件名，拒绝路径穿越。
- 基准脚本报告新增 `tokens.cost_usd`、`priced_calls`、`cost_source`、`budget_ok`，未收录模型明确标为 `unpriced`，不再把 `0.0` 当成真实成本。
- 新增 `--allow-test-changes`：任务显式要求补回归测试时，允许 `tests/` 变更而不判基准失败。

### Tests

- `tests/test_routes_sweep.py::test_autopilot_run_view_http`：列表、详情、路径穿越 400、缺失 404。
- 后端定向 94 passed；非 UI 全量 2124 passed、17 skipped、168 deselected，699.26s；前端 `check:i18n` 1037 keys、`tsc -b` 与 `vite build` 通过。

## [1.5.33] - 2026-12-11

### Fixed

- `grep(path=文件)` 之前走 `os.walk`，传单个文件时永远返回 `no matches`，模型会在真实仓库里反复重试同一条搜索。现在单文件路径直接扫描该文件，`glob` 过滤仍生效。
- 补充单文件 grep 回归测试；第三方 `python-dotenv` 基准用 `qwen3.8-max` 跑通 3 轮、98 次工具调用、4 个源文件、295 项全量测试。

## [1.5.32] - 2026-12-11

### Fixed

- Autopilot 修复轮提示词补上当前工作区 diff 摘要。此前 `render_repair_prompt` 接收了 `diff` 却没有渲染，模型只能看到失败测试，容易重复上一轮已经证明无效的改法。
- `scripts/run_autopilot_bench.py` 的最终独立测试改为按 fixture 声明的 shell 命令执行，修复 `PYTHONPATH=src python -m pytest` 被 `split()` 后当成可执行文件名的问题。

### Tests

- `tests/test_autopilot.py` 增加修复轮提示词包含 diff、且不残留占位符的断言；当前 27 项。

## [1.5.31] - 2026-12-11

### Added

- Autopilot 同一轮内新增“全模型 5xx/503”退避重试：默认 3 次、30s/60s/120s，任务总时限内生效；退避重试不占用轮次和连续错误预算。
- CLI 新增 `--provider-retry-limit` 与 `--provider-retry-backoff`，可关闭或调整退避；状态账本记录 `provider_error_retries` 与每轮 `provider_retries`。

### Fixed

- 2026-12-11 长任务验收中遇到全模型同时 503 时，Autopilot 会在两轮内直接 failed；现在短暂网关抖动会先在同一轮内等待恢复，只有持续不可用才按连续错误预算失败。
- 非 provider 错误（如 `SyntaxError`、4xx 请求错误）不重试，避免把代码/参数错误拖成退避等待。

### Tests

- `tests/test_autopilot.py` 增加 503 同轮重试、非 provider 错误不重试、重试上限三项；`tests/test_cli_autopilot.py` 校验新参数已注册。

## [1.5.30] - 2026-12-11

### Added

- 流式调用的停顿保护 `provider.stream_stall_timeout_sec`（默认 30s）：超过该时长没有任何 chunk，立即中止当前模型并切后备模型，不再等 LiteLLM 的 120s 请求超时。
- 后备链存在时，同一模型最多重试一次就切换；避免 8 个候选每个重试 3 次把一次任务拖到数分钟。

### Fixed

- 模型只回响应头、不吐内容时，任务不再空耗 240s 墙钟；停顿发生在首个可见输出前会切后备模型，已经开始输出则如实报错，避免重复半截回答。

## [1.5.29] - 2026-12-11

### Added

- `scripts/run_local_tasks.py` 自动采集 `token_usage` 增量，新增 `--token-db`、`--max-input-per-task`、`--baseline-report`，token 门禁不再靠手工查库。
- 按任务基线的相对门禁：同任务 input 超过基线 15%，或成功任务均值超过基线 15%，直接失败；绝对上限只做离群保护。

### Fixed

- 内联编辑首次 7 秒超时或空输出时自动重试一次，避免把 12 秒尾部直接抛给编辑器；`unchanged` 是明确决定，不重试。

### Changed

- token 复测口径固定为同模型、`max_tool_rounds=5`、只统计成功任务；复杂重构不塞进同一个成本门禁。

## [1.5.28] - 2026-12-10

### Added

- `provider.inline_model`：主 Agent 与内联编辑可使用不同模型；设置页“模型 → 高级”可填写，留空复用主模型。
- 内联单次调用 12 秒硬超时，网关挂起时不再让客户端等 30 秒。

### Fixed

- 内联模型原样回显选区时返回 `ok=false` / `unchanged=true`，不再把“没改”当成功。
- 清理内联输出里的围栏旁白、先回显旧代码再解释再给新代码的文本，以及旁白与代码粘连的前缀。

### Changed

- 生产主模型切到 `Agents-A1`，内联编辑切到 `deepseek-v4.1-flash`：30 次内联 29 次成功、p50 2.85s、p95 4.36s，未修改回显 0 次。

## [1.5.27] - 2026-12-10

### Fixed

- 剥离内联输出中“旁白 + 代码”粘连的前缀，避免把解释写进文件。

## [1.5.26] - 2026-12-10

### Fixed

- 剥离代码块前、代码块后的解释性旁白，保留最后一段实际替换代码。

## [1.5.25] - 2026-12-10

### Fixed

- 内联模型原样回显选区时标记失败，避免编辑器显示假修改。

## [1.5.24] - 2026-12-10

### Added

- 内联编辑独立模型 `provider.inline_model`，主 Agent 可用低 TTFT 模型而不牺牲代码改写质量。

## [1.5.23] - 2026-12-10

### Added

- 模型轮换池：设置页新增“扫描全部模型，建立轮换池”，并发探活端点声明的模型，跳过额度耗尽项，选出主模型与最多 8 个后备。
- `POST /api/models/auto-select` 支持 `include_all` / `max_fallbacks`；全量模式上限 24 个候选、90 秒超时，过滤 embedding、语音、图片等非对话模型。

### Fixed

- 内联编辑清洗模型写在正文里的“Thinking Process/思考过程”旁白、回显的 `</selection>` 标签，以及同一行代码前的说明文字，避免把解释写进文件。

### Changed

- 任意 429 都立即切下一个模型，不再为普通限流白等 1+2+4 秒；空回答回退也会继续沿后备链走，不会停在第一个后备。
- Phase 3 编辑器桥接降级为可选入口，主线回到 Agent 核心与模型可用性。

## [1.5.22] - 2026-12-10

### Added

- `POST /api/inline_edit/warmup`：连接后后台预热一次内联模型，减少首次编辑的冷启动；只返回耗时，不产生建议、不写文件。
- VS Code 扩展：连接成功后自动预热（10 分钟节流），新增 `Spark: NES 使用统计`，记录展示/接受/忽略数与接受率。
- `extensions/vscode/build_vsix.sh`：离线生成可安装 `.vsix`，不依赖 `@vscode/vsce`。
- `evals/inline/review.html`：载入基准 JSON，逐条接受/拒绝并导出真人接受率。

## [1.5.21] - 2026-12-10

### Added

- VS Code 自动 NES（默认关闭）：停笔 700ms 后在普通代码行给灰色建议，`Tab` 接受、`Esc` 忽略；注释、字符串、空行、非代码文件不请求模型，切换编辑器/继续输入会中止旧请求。
- 内联基准：`evals/inline/edit-scenarios.json`（30 个 Python/TypeScript/Go 场景）、`evals/inline/nes-negatives.json`（20 个不应触发反例）、`scripts/bench_inline.py`。
- 首轮实测：30/30 返回、27/30 匹配、p50 855ms、p95 1004ms（预热后）；NES 反例 20/20 被拦截。

### Fixed

- 内联编辑按选区长度设置 `max_tokens`（600–2000），避免推理模型把预算花在隐藏思考上；长选区不再被固定 600 截断。

## [1.5.20] - 2026-12-10

### Fixed

- 免费额度 429 的识别补上中文网关文案“额度已用完”。此前只认 `free_quota_exhausted`，实际网关返回中文时仍会 1+2+4 秒重试，内联编辑白等约 10 秒才切 fallback。

## [1.5.19] - 2026-12-10

### Fixed

- 免费额度 429（`free_quota_exhausted`）不再走 1/2/4 秒退避重试，直接切 `fallback_models`；内联编辑从 10s 降到接近 fallback 模型自身耗时。

## [1.5.18] - 2026-12-10

### Fixed

- 内联编辑不再把推理过程当代码：`generate_inline_edit` 不再向推理型模型传 `reasoning_effort`，并从任意位置的代码围栏中提取替换片段；模型若把“让我想想”写进正文，也只取围栏内的代码。
- 增加“解释 + 围栏代码”回归测试，避免把整段说明写进文件。

## [1.5.17] - 2026-12-10

### Fixed

- VS Code 扩展的远程鉴权：公网 Spark 的 API 只认 `X-Spark-Token`，浏览器 Cookie 会被 401。新增 `Spark: 用配对码登录`（`POST /api/pair/claim`）与 `Spark: 粘贴远程 Token`，Token 存 SecretStorage；本地账号 Cookie 保留为回退。
- 扩展命令与 README 同步区分“本机账号登录”和“远程配对/Token”，避免用户拿 Cookie 撞公网 401。

## [1.5.16] - 2026-12-10

### Added

- Phase 3 编辑器桥接起步：`extensions/vscode/` 无构建步骤的 VS Code 扩展，支持登录、选中代码自然语言改写、左右 diff 预览、显式接受后走 `POST /api/inline_edit/apply`，以及手动 NES 插入；凭据存 SecretStorage，远程地址只允许 https。
- Phase 3 执行计划：`docs/PHASE-3-EXECUTION-PLAN.md`，先做内联编辑与 NES，完整 Tab 补全继续押后。
- Phase 2 过门裁决：`docs/mvp/PHASE2-GATE-DECISION.md`，记录 CPU 参考机标定、agnes TTFT 达标与 token -30% 的明确未达标。

### Changed

- Phase 2 收口：检索、TTFT（路由到 agnes-3.0-flash）、Goal、全量测试通过；token 成本作为 P0 风险带入 Phase 3，不再宣称 -30%。

## [1.5.15] - 2026-12-10

### Added

- 免费模型自动检测：`POST /api/models/auto-select` 从端点声明的 free 模型中逐个真实探活，选中第一个可用并其余可用设为 fallback；设置页新增「自动检测可用模型」按钮。单模型 `free_quota_exhausted` 429 继续扫下一个，普通 429 停止。
- Phase 2 检索增强：查询侧领域同义词、意图识别、路径先验与标识符加权，50 条冻结查询 `recall@10` 从 62% 提升到 86%。
- 模型记分牌：每次调用持久化 `ttft_ms`（schema v15），`GET /api/models/scoreboard` 与设置页展示本地实测 p50/p95；路由在同能力档内按 TTFT 重排并返回理由。
- Goal 自动续跑：`GoalRunner` 带连续两轮无进展、最大轮次、预算、取消等停止条件；`goals` 表新增 `last_run_at/stop_reason/evidence_json/auto_turns`（schema v16）；Web 横幅只提示，用户点「继续」后才后台推进。
- 本地任务集：`evals/local_tasks/` 10 个夹具，覆盖单文件修复、双文件功能、测试生成、重构与跨文件 CLI。

### Fixed

- `.pypirc` 未在沙箱敏感文件名中，真实凭据可能被读入上下文；已补入 `_SENSITIVE_NAMES` 并由 `tests/test_privacy_ten_repos.py` 守住。
- `generate_image` / `edit_image` 未归入写工具，full-auto 下出现 `no approver`；历史重载后工具结果 JSON 字符串使图片卡退化，已在 `ToolBlock.imageUrlsOf` 解析字符串。

## [1.5.14] - 2026-12-08

### Added

- 会话内图片编辑：新增 `edit_image` 工具，走 OpenAI 兼容 `/images/edits`，以 multipart 上传工作区源图与可选 PNG 遮罩；输入只允许工作区/额外目录内的 PNG/JPEG/WebP，单文件上限 20MB，输出仍落 `.spark/images` 并在前端工具卡直接渲染。`generate_image` 与 `edit_image` 共享响应解码与落盘路径。

## [1.5.13] - 2026-12-08

### Added

- 登录页页脚显示构建版本号。Vite 从 `web/package.json` 读取版本并注入 `__APP_VERSION__`，每次发版都会随页面刷新，线上新旧一眼可辨。

## [1.5.12] - 2026-12-08

### Added

- 会话内图片生成：`generate_image` 工具走 OpenAI 兼容 `/images/generations`，产物存到 `<workdir>/.spark/images`，前端工具卡直接渲染；新增 `GET /api/files` 只读该目录下的图片，路径越界一律 404。默认图片模型 `gpt-image-1`，可用参数或 `SPARK_IMAGE_MODEL` 覆盖。
- API Key 托管：`spark/secrets.py` 在系统钥匙串可用时把密钥存进去、配置文件只留 `keyring://spark/<slot>` 引用；没有后端（容器/CI）时回退明文 + 0600。`SPARK_SECRET_STORE=file|keyring|auto` 可强制策略。
- Windows 写路径兜底：Job Object 之上增加应用层白名单，解析重定向与 `tee`/`Copy`/`Out-File` 等显式写目标，越出工作目录直接拒绝；程序内部写文件的边界仍在 `os_sandbox` 文档里如实标注。

### Changed

- 拆分 170 行的 `_handle_chat_stream`：SSE 生命周期、事件收集、slash/预检各自成函数，主流程只保留编排。
- mypy 全仓零错误：给 `web/state_parts`、`core`、`sqlite`、`tools/registry_parts` 的 mixin 补 `TYPE_CHECKING` 组合面声明，715 条错误清零；CI 增加 `mypy src/spark` 门。工具签名统一用 `ExecSandbox` 协议，不再名义上要求 `WorkdirSandbox`。
- 无障碍测试抗抖动：全量并行下 axe 首次报告低对比度时等一拍复核，两次都红才算回归；浏览器就绪等待从 10s 放宽到 30s。

## [1.5.11] - 2026-12-08

### Fixed

- 全仓审计抓到一处启动期 NameError：`cli.py` 在 TUI 启动路径调用 `asyncio.run(_boot_mcp(...))`，但整个文件从未 `import asyncio`。走 `spark`（无参数）/ TUI 的用户会在连 MCP 那一步直接崩。补导入并加回归测试，锁住"用到 + 导入"两侧。

### Changed

- 冷启动提速：`chromadb`（导入约 1.9s、装包上百 MB）与 `mcp` SDK（导入约 1.2s）改为按需惰性导入。`spark.web.server` 的模块导入从 4.7s 降到约 2.1s；没配 MCP、没开向量记忆的部署不再为它们付启动成本。
- Bandit 归零：会话目录名 sha1 标注 `usedforsecurity=False`，参数化的 `shell=shell` 与 `eos_token="</s>"` 加精确 `# nosec` 说明，全仓 0 issue。

### Docs

- `docs/FEATURES.md` 的 i18n 门禁数字与实测对齐（750 keys / 696 个 `t()`）。

## [1.5.10] - 2026-12-08

### Fixed

- `spark --version` 报旧版本：`installed_version()` 原来优先读 `importlib.metadata`，本机遗留的 `spark_agent-1.5.0.dist-info` 把 1.5.9 盖成 1.5.0。改为源码 `spark.__version__` 优先、元数据兜底，并加回归测试（伪造 dist-info 版本 1.5.0 仍须报当前版本）。
- `GET /api/status` 增加 `version` 字段：之前线上只能靠 `docker exec` 才知道跑的是哪版，监控与排障看不到。

## [1.5.9] - 2026-12-08

### Added

- `scripts/model_matrix.py`：同一 OpenAI 兼容端点上跑 5 项任务（基础回答 / 工具调用 / 严格 JSON / 6000 字长文取暗号 / 多轮指令跟随），含网络抖动退避重试。实测 6 个模型，产出 `Spark-模型矩阵-2026-12-08.md`。
- `scripts/prod_smoke.py` 增加断线重连段：中途丢弃 SSE 再带 cursor 续流，并验证取消后同一会话还能正常开新回合。

### Fixed

- 思考型模型把预算烧在 `reasoning_content` 上、正文为空且 `finish_reason=length` 时，前端原来只显示空气泡。现在明确回一句“输出被 max_tokens 截断，正文为空”，并提示调大上限；有工具调用或正常正文时不插入该提示。

## [1.5.8] - 2026-12-07

### Fixed

- 同一会话并发提交不再静默排队：之前第二个标签页发消息会阻塞在 `turn_lock` 上等前一轮几分钟，浏览器只看到“正在生成”却一直不动。现在拿不到锁立即回 `turn_error`（`code=session_busy`）并提示「等这一轮跑完，或新开会话」，锁释放统一走 `finally`，断连/异常都不会把会话永久锁死。

## [1.5.7] - 2026-12-07

### Changed（删旧逻辑，不留兼容分支）

- 移除 `SPARK_WEB_LEGACY` 裸 `data:` 帧模式：SSE 一律发 v1 信封（`v/session_id/turn_id/seq`）。`session_stream` 不再有 `legacy` 参数分支，`_handlers_chat` 不再按开关清空会话/轮次 id，`state` 不再读该环境变量。
- 前端删掉 `PROVIDER_OPTIONS` 兼容导出：选项列表只来自 `GET /api/providers/presets`，接口失败时回退到 `PROVIDER_LABELS` 的键（仍是文案表，不是第二份契约）。

### Changed（合并重复）

- tree-sitter 取节点文本只保留 `symbol_graph.node_text` 一份，`repo_map` 改为复用，删掉自己的实现。

### Tests

- 裸帧/legacy 环境变量用例删除，改为断言「所有帧都带 v1 信封」；SSE 套件 15 passed。

## [1.5.6] - 2026-12-07

### Added

- 设置页与模型档案页的 provider 下拉改为读 `GET /api/providers/presets`：合法清单只留后端一份，前端 `providerOptions.ts` 退化为「值 → i18n key」文案映射，查不到的 provider 直接显示原值而不会消失。后端新增 provider 时前端零改动。
- 模型档案编辑器新增预设 chips：点一下即填充 provider / base_url / model / 名称 / Key 环境变量，仍可手改；接口失败时静默降级为纯手填，不阻塞设置页。
- 补三条 SSE 长连接契约测试：环外 cursor 重连返回 `reset_required`、带 cursor 重连只补缺口并以 `done` 收尾、空闲长连接按 `HEARTBEAT_SECS` 发 keep-alive。

### Changed

- `build_context_block` 的知识库块与语义代码块合并为 `textutil.render_budgeted_block`，两处不再各写一遍「包 tag + 预算截断」。
- 源码遍历只保留 `symbol_graph.iter_source_files` 一份（跳过依赖目录、限大小与数量），`tools/symbols.py` 改为复用，删掉自己那套 `rglob` 与重复跳目录集合。
- 新增 import-linter 契约 `os-sandbox-is-mechanism`：`tools/os_sandbox.py` 只做平台机制包装，不得反过来读策略，避免「要不要沙箱」出现第二个决策点。

## [1.5.5] - 2026-12-07

### Added

- provider 预设补到 18 个：新增 OpenRouter、硅基流动、Groq、Mistral、LM Studio、vLLM/SGLang 自建。它们全部复用同一条 OpenAI 兼容路径，不新增适配器；新端点只要支持 `/v1/chat/completions` + `/v1/models`，填 base_url 与 Key 就能用「拉取模型」拿到真实 model id。
- `GET /api/providers/presets` 只读接口：把 config 的 `PROVIDER_NAMES` 与 `PRESETS` 一起暴露，供设置页后续取代前端那份手抄的 provider 清单（第三份清单）。

### Changed

- `providers/factory.py` 不再手抄 provider 合法名单，改用 `config.PROVIDER_NAMES`；新增后端时只需改一处字面量。
- 文档校正：`docs/FEATURES.md` 的 i18n 数字改为构建门禁实测值（749 keys / 695 次 `t()`）；`docs/CORE_CAPABILITY_GAPS.md` 与 `docs/builtin-dev-kit.md` 的 MCP 内置精选从 10/7 校正为实际的 11 个。

## [1.5.4] - 2026-12-07

### Fixed

- 缺失的静态资源不再回退到 `index.html`：此前 `/assets/index-<旧哈希>.js` 这类已删除的包会以 `200 text/html` 返回，浏览器按 JS 解析直接白屏，且带 `immutable` 缓存头把错误钉死。现在 `/assets/*` 与带扩展名的路径一律 404（`no-store`），只有无扩展名的 SPA 路由才回 index。

## [1.5.3] - 2026-12-07

### Added

- 工作台大文件分页预览：`/api/fs/read` 支持 `offset`，按字符分页（每页 10 万字符），超过一页的文件预览底部出现「加载更多」，不必一次性把几十 MB 塞进前端。
- 会话搜索「消息命中」超过 12 条时给出「查看全部 N 条 / 收起」，换关键词自动收起。

### Changed

- 归档验收遗留的 5 条测试会话（`只回复 …`）：只打归档标记、不删除，列表里带「已归档」标签且可随时恢复。

## [1.5.2] - 2026-12-07

### Added

- 右侧工作台支持图片预览：`/api/fs/raw` 只放行 png/jpg/jpeg/gif/webp/bmp/ico/avif（≤12MB、带 nosniff），右栏直接渲染并显示体积，另给「新窗口打开」直链；非图片二进制仍走原提示。
- 会话搜索接上后端全文检索：侧栏输入 ≥2 字后 debounce 250ms 调 `/api/sessions/search`（FTS5 trigram，中文友好），新增「消息命中」区块，命中片段按关键词高亮，标题命中的会话单独标注。

### Fixed

- 会话行元信息字号上调后对比度不足（axe `color-contrast` serious），恢复为不透明 `ink3`。

## [1.5.1] - 2026-12-07

### Changed

- 前端界面舒适度整体上调：字号令牌抬高（`xs 12 / sm 13 / base 14 / md 15.5`），Markdown 正文由 15px 提到 16px、行高 1.75；消息流左右留白加大，会话列表行标题 13.5px、元信息 11.5px，工作区为 `workspace` 时不再重复展示文件条。
- 输入区工具条改为单行横滑（`composer-toolbar`，隐藏滚动条），窄屏不再换行挤压；底部适配 `env(safe-area-inset-bottom)`，全面屏机型不再贴边。
- 右侧工作台标签字号 10.5→11.5px、图标 12→13px、点击区加宽；空目录态补一行引导文案（`rightPanel.emptyDirHint`）。
- 顶栏会话成本字号 10.5→11px。
- 助手回合加轻量容器：纯文本回复贴合内容宽度，带工具/计划/思考的回合保持整行，长对话按轮次可分辨；用户气泡正文 13.5→14px。
- 虚拟列表高度估算按 16px/1.75 行高重算（40 字/行、28px 行高），滚动不再忽大忽小。
- 模型回执栏移动端只保留模型与主链状态（延迟/token/成本随宽度隐藏），从三行回到一行。
- 设置弹层手机端改为全屏 sheet（100dvh、无圆角、顶到状态栏），桌面端保持居中窗口。
- 模型入口：移动端顶栏模型名从纯文本改为按钮（带下拉角标，26px 点击区），点击直接进「设置-模型」；会话抽屉底部状态栏的模型名同样可点。
- 模型档案默认展开，并在保存配置时提示当前会话实际由哪个档案接管（`settings.savedProfileOverride`），避免「改了 Model 没反应」的误解。
- 「应用到当前会话」按钮不再折成两行；设置内容区底部留白，末张卡片不被保存条压住。
- 版本号改为以仓库 `pyproject.toml` 为准（镜像内预构建依赖树里的 `spark-agent` 元数据会滞后），容器内 `spark.__version__` 与镜像 tag 对齐。

## [1.5.0] - 2026-12-07

### Changed

- 控制流以**线上实际运行的实现**为准完成合并：`AgentLoop` 拆为 `core/llm_round.py`（单轮调用）、`core/usage.py`（token 计账）、`core/turn_state.py`（可序列化回合状态），LangGraph 状态机（`core/graph.py`）成为唯一真相源，手写 while 循环彻底移除。
- 状态类型统一为 `AgentTurnState`，`turn_state.py` 保留 `AgentTurnState = TurnState` 别名，两条导入路径都可用。
- 新增 `ports/` 端口层（`ExecSandbox`、index、mcp、patch），工具经协议边界访问沙箱；存储层拆为 `sessions.py` + `messages.py` + `checkpoints.py`。
- 退役 `spark/app/agent`（`src/spark` 零引用），`tests/test_app_agent_fake.py` 改为模块级 skip 保留历史。
- 前端补齐线上产物携带的 8 个 i18n 键（错误卡片引导、模型配置按钮、成本提示、语言切换提示、登录探测文案），并把这些硬编码中文全部换成 `t()`。

### Verified

- 后端 **59 passed**（graph_routing / langgraph_path / turn_recovery / domain_ports / loop / checkpoints / startup_imports / turn_metrics / control_report / web_port / cli_transport_relay / symbol_graph）。
- 线上 SQLite 三库 schema 比对无漂移：多出的 `compact_from / keywords / forked_from / checklist / checkpoint_id` 五列均由既有 `ALTER TABLE` 补列产生。
- 前端 `npm run build` 通过，i18n gate **743 keys aligned / 689 `t()` resolved**，无硬编码中文 UI。
- 镜像 `spark:1.5.0-accounts` 部署，容器 healthy，首页与 `/_ops/health` 均 200。

## [1.4.0] - 2026-12-03

### Added

- 设置「系统」组接回 **MCP 服务器**页：列出已配置 server，支持新增、删除、改名，stdio / sse / streamable_http 三种传输；stdio 填命令与参数，远程填 URL、请求头和超时。
- 每个 server 可配置只读工具与工具 allowlist；allowlist 支持空格分隔的 glob，留空保持“暴露该 server 全部工具”的兼容行为。环境变量按需展示并按掩码回显，HTTP 敏感头保持 `[REDACTED]`，保存时只恢复同一命令/同一 URL 的原值。
- `/api/config` 增加 `mcp_status`：每个已配置 server 的 `connected` 与工具数量；设置页显示「已连接 · N 个工具」或「未连接」，并保留启动错误列表与「刷新状态」。
- 恢复 MCP Registry 浏览：调用 `/api/mcp/registry/search`，显示官方 registry + Glama 评分 + 国内可用性；网络不可达时展示离线样本。stdio / remote 条目均可一键加入当前表单，保存后由既有 `McpBridge` 重建连接。
- 设置页同时完成 1.3.1 UI 打磨：浏览器工具栏/右栏可折叠，手机端 Field 标签与 hint 上下排列，设置页演示条收窄、测试结果上移、环境变量与推理强度收进「高级设置」。

### Verified

- MCP / 设置后端回归 **60 passed**，产品定位 **5 passed**，MCP 设置 UI 新用例 **1 passed**；设置页全 tab 渲染与控制点击 **3 passed**。
- 前端构建通过，i18n gate **537 keys aligned / 510 `t()` resolved**，无硬编码中文 UI；SettingsModal 独立 chunk 约 59KB。
- 临时 MCP stdio demo 服务实测：`/api/config` 返回 `mcp_status=[{name:"demo", connected:true, tools:1}]`，设置页显示「已连接 · 1 个工具」。
- 截图：`docs/mvp/screenshots/desktop-mcp-1.4.0.png`、`mobile-mcp-1.4.0.png`。

### Boundary

- 1.4.0 是 MCP 工具网关 v1 的第一切片：恢复配置与发现入口，不改动既有审批链。工具调用仍走 Spark 的 `mcp__server__tool` 注册与 policy；`allowed_tools` 为空时保持历史行为。
- 内置精选入口未接回（旧版 8 个预设尚未迁入）；审计事件与冷启动 p95 指标未在本版本给出数据。Registry 一键加入依赖本机有对应命令（npx / uvx / 可执行文件）。
- 远程 MCP 仍受网络与鉴权影响；本版本不做公共插件市场、OAuth 托管或 server 版本治理。

## [1.3.0] - 2026-12-03

### Added

- 工作台接回内置浏览器：`BrowserPanel` 使用真实 Playwright 页面，后端 `browser_api` 暴露 state / shot / navigate / action / close；面板与 Agent 工具共享同一个 page，不启动第二个浏览器。
- 地址栏空值打开 Bing 首页，裸词走 Bing 搜索；后退、前进、刷新、点击截图坐标、向页面焦点输入文本与回车都经后端转发。截图按 revision 轮询，未变化不重复下载。
- 桌面入口：工作台第四页签、工具菜单与命令面板；手机入口：头部「网页」按钮打开全屏 sheet。工作台右栏在网页页签加宽到 560px。
- 失败态：Playwright 缺失或 CDP 配置错误时显示安装提示与「重试」；新增 `close_worker` 与 `/api/browser/close`，重试先关闭旧 worker，改配置后无需重启 Spark。
- `tests/test_browser.py` 新增 close 幂等测试，`tests/test_routes_sweep.py` 新增关闭路由测试；`tests/test_product_positioning.py` 与 `tests/test_ui_browser.py` 同步四页签与 BrowserPanel 断言。
- Agent 设置页补回「浏览器站点规则」textarea：每行一条 `host=动作`，随 `/api/settings` 保存，修复 `test_browser_site_rules_roundtrip` 只有后端字段、没有真实控件的缺口。

### Verified

- 浏览器工具 **21 passed**，工作台 UI **11 passed**，完整 UI 交互 **3 passed**，设置站点规则 **1 passed**，路由与定位 **64 passed**，核心回归 **65 passed**；后端 `browser_open` / `live_state` / `live_screenshot` 在 `/tmp/spark-browser-smoke` 冒烟通过。
- 非浏览器全量首轮 **1,973 passed、14 skipped、4 failed**（331.05s）。4 项均为启用 Playwright 后暴露的 0.x 过期 UI 断言：1 项并行抖动串行通过，2 项本地模型卡片在 1.x 壳层已不存在而标注 skip，1 项英文检查收窄到设置对话框后通过。完整统计与边界见 `docs/mvp/VERIFICATION-1.3.0.md`。
- 8126 真实 Provider 环境手工验收：桌面 1440×900 在工作台「网页」页签打开本地验收页，点击按钮回显 `SPARK_BROWSER_CLICK_OK`，输入 `BROWSER_TYPE_OK` 并回显；手机 390×844 全屏网页 sheet 显示同一页面。
- 截图：`docs/mvp/screenshots/desktop-browser-1.3.0.png`、`mobile-browser-1.3.0.png`；完整回归见 `docs/mvp/VERIFICATION-1.3.0.md`。

### Boundary

- 1.3.0 只做单页实时视口；多标签、下载管理、DevTools、录制回放与浏览器内独立登录态管理未进入本版本。
- 浏览器页面仍受工作区沙箱与站点规则约束；`file://` 只允许工作区内的本地文件，远程页面通过 Playwright 的默认网络策略加载。

## [1.2.0] - 2026-12-03

### Added

- 工作台接回内置终端：`TerminalPanel` 使用 xterm.js + FitAddon，经 SSE 消费 `pty_data` / `pty_exit`，按键与窗口尺寸转发到真实 PTY；后端 shell 的 cwd 被限制在会话工作区内。
- 桌面入口：工作台第三个页签、头部工具菜单、命令面板与 Ctrl + 反引号 快捷键；手机入口：头部终端按钮打开全屏终端，关闭即结束 shell。
- 终端失败态：PTY 缺失时返回明确安装提示与「重开终端」，shell 退出后显示 `Shell 已退出` 并可重开；切走页签保持连接，关闭页签回收。
- `ptyprocess`（Linux/macOS）与 `pywinpty`（Windows）进入核心依赖，默认 `uv sync` 后终端不再返回 501。

### Changed

- `tests/test_product_positioning.py` 从“工作台只能有文件/变更”改为允许 `TerminalPanel`，同时继续禁止 ExecutionGraph / WorkbenchPanel 回到主界面。
- `RightPanel` 在终端页签加宽到 500px，文件/变更仍为 340px。

### Verified

- PTY 后端测试 **10 passed**；核心回归 **65 passed**；前端 i18n 464 keys / 414 `t()` 全解析，387 modules，主包 278.80KB（gzip 84.01KB）。
- 8126 真实 Provider 环境手工验收：桌面 1440×900 执行 `pwd && echo SPARK_TERMINAL_OK`，输出 `/home/user/SparkProjects` 与 `SPARK_TERMINAL_OK`；手机 390×844 全屏终端执行 `echo MOBILE_TERM_OK` 并回显。
- 截图：`docs/mvp/screenshots/desktop-terminal-1.2.0.png`、`mobile-terminal-1.2.0.png`；全量回归见 `docs/mvp/VERIFICATION-1.2.0.md`。

### Boundary

- 1.2.0 只做一个终端页签；多标签、命令历史搜索与持久化终端未进入本版本。
- 终端命令按产品设计不走逐项审批；cwd 沙箱不是完整 OS 沙箱，shell 内的绝对路径写入仍取决于宿主权限。

## [1.1.1] - 2026-12-03

### Fixed

- `spark web` / `spark desktop` 不再默认把 Spark 自己的源码目录交给 Agent：从源码仓库启动时，工作区自动切到 `~/SparkProjects` 并打印原因；显式 `--workdir` 或 `SPARK_WORKDIR` 可覆盖。普通用户项目目录仍保持当前目录。
- 新增 `tests/test_workdir_defaults.py`，覆盖源码目录识别、显式目录优先、环境变量与普通项目四种路径。
- 修复后台任务持久化竞态：短命令可能在 `INSERT` 之前就完成并 `UPDATE`，导致落库行没有输出；现在先插入任务行，再启动读取线程。
- 用独立示例项目 `~/SparkProjects/notes-app` 重跑真实 Provider 验收，替换 README 与验收截图，避免再拿 Spark 自己的代码当演示项目。

### Verified

- 真实 Provider Web E2E **2 passed**；工作区单测 **4 passed**；核心回归、前端构建与全量回归见 `docs/mvp/VERIFICATION-1.1.1.md`。

## [1.1.0] - 2026-12-03

### Changed

- 真实 Provider 返回主路径：用外部公网 OpenAI 兼容端点完成 Web 端到端验收，流式文本、`list_dir` 工具调用、工具结果回填与最终回答均走真实模型，不再依赖本地 stub。
- `tests/test_real_provider_smoke.py` 增加 Web Agent 工具调用用例：新建会话、读取 SSE、断言恰好一次 `tool_start`、文本增量与 `done`；设置 `SPARK_REAL_BASE` 后执行。

### Verified

- 外部真实端点：`provider=openai_compat`、`demo_mode=false`、`model=free-ai`，桌面 1440×900 与手机 390×844 均收到流式回复并完成 `list_dir`。
- 真实 Provider 合同测试 **2 passed**；核心回归 **65 passed**；前端 i18n 通过，383 modules，主包 274.93KB（gzip 83.04KB）。
- 版本、README、验收记录与截图统一到 1.1.0。

### Boundary

- 本次外部验收使用公开匿名端点，只证明真实网络、流式与工具调用链路；不代表商业账号的配额、计费与区域网络。
- 原生协议预设（Anthropic/OpenAI/Gemini/Azure/Bedrock）仍走 LiteLLM 适配，未在本版本接真实 Key 做 E2E。

## [1.0.9] - 2026-12-03

### Changed

- 首次引导的审批说明同步为默认 `full-auto`：写文件、跑命令直接执行，可在 Agent 页关闭后回到逐项审批。
- 新增本地 OpenAI 兼容端点契约测试，覆盖流式文本、usage 尾帧、工具调用参数聚合与真实 LiteLLM 请求格式。

### Fixed

- POSIX 上 `run_bounded` 让子进程以独立会话启动。此前缺少可选 `psutil` 时，超时清理会走 `killpg` 并误杀调用方进程组，导致全量测试在 `tests/test_proc.py` 处无输出终止；现在超时只清理子进程树。
- `tests/test_routes_sweep.py` 的无待审批契约改为当前行为：`full-auto` 下 `POST /api/approval` 返回 `200 {"handled": false, "note": "approval_disabled"}`，不再断言旧的 400。
- `tests/test_p1_fixes.py` 的本地 overlay 测试改为设置 `approval = "suggest"`，并断言仓库本地配置仍不能覆盖用户的 `full-auto` 选择。

### Verified

- Provider 契约测试 2 项通过；核心回归 65 项通过；进程工具测试 9 项通过。
- 本地回环 OpenAI 兼容端点跑通 Spark Web 真实 Provider 路径：`provider=openai_compat`、`demo_mode=false`，流式回复正常。
- 全量测试：1,954 项收集，1,941 passed、13 skipped、0 failed；结果见 `docs/mvp/VERIFICATION-1.0.9.md`。

## [1.0.8] - 2026-12-03

### Changed

- `workdir_only` 与 `sandbox_mode` 合并为单一沙箱来源：删除 `workdir_only` 字段、模板、序列化、设置读写与前端 payload，约束仍由 `sandbox_mode` 执行。
- i18n 闸门增加“每个 key 必须被源码引用”的检查，并识别 `approval.risk.` / `approval.note.` / `shortcuts.action.` 动态前缀。

### Removed

- 60 个无外部引用的前端 API 函数与 28 个孤立类型，`web/src/api.ts` 从 1,782 行降到 713 行。
- 1,328 条未引用 i18n 词条（中英各 664），`web/src/i18n.ts` 从 2,320 行降到 956 行，保留 455 个键。
- 无导入的前端模块 `RemotePush.tsx`、`Visuals.tsx`、`remotePush.ts`，以及对应 push API 与文案。
- 配置文档、示例配置和 `AGENTS.md` 中已不存在的 `workdir_only` 说明。

### Verified

- 前端构建通过：383 modules，主包 274.89KB（gzip 83.06KB），SettingsModal 44.36KB；较 1.0.7 主包缩小 20.2%。
- i18n gate：455 keys aligned，400 个 `t()` 调用全部解析。
- 核心回归 64 项通过；设置/审批后端回归通过。
- 桌面 1440×900 浏览器复查首屏、模型页与 Agent 页，未出现裸 i18n key。
- 验收记录：`docs/mvp/VERIFICATION-1.0.8.md`。

## [1.0.7] - 2026-12-03

### Changed

- 默认审批从 `suggest` 改为 `full-auto`：所有工具调用直接执行；deny 规则、保护路径与沙箱仍拦截。
- Agent 页六档审批模式收成一个“全局自动通过”开关（开=`full-auto`，关=`suggest`）。
- CLI 帮助文案同步为“默认 full-auto，全局自动通过”。
- 本地 `~/.spark/config.toml` 切到 `full-auto`。

### Removed

- 高级页审批档案入口，以及前端 `saveApprovalProfile` / `deleteApprovalProfile` / `activateApprovalProfile` API。
- 审批档案与旧六档模式的未引用 i18n key；未使用的 `MVP_SETTINGS_GROUP_KEYS`。
- 后端审批档案能力保留给 CLI/ACP，不再在前端暴露重复入口。

### Verified

- 默认 `full-auto` 下 Mock `create file` 直接写入、不弹审批；关闭开关后审批卡重新出现。
- 61 项配置/策略/版本/前端不变量/Mock 写文件测试通过。
- 桌面 1440×900 与手机 390×844 浏览器 E2E；截图见 `docs/mvp/screenshots/*-1.0.7.png`。
- 验收记录：`docs/mvp/VERIFICATION-1.0.7.md`。

## [1.0.6] - 2026-12-03

### Docs

- 重写 `README.md` / `README_zh.md` 为 1.0 MVP 叙事：对话第一界面、文件/变更、写审批、检查点、手机/桌面、单端点模型、上下文预算。
- 明确列出 1.0 不包含的旧能力，不再宣传已移除的浏览器、终端、MCP、Skills、队列、回放、多模型档案与远程配对。
- 快速开始改为 `uv sync` / `uv run spark init` / `uv run spark web`，并提供 Mock 写文件审批演示。

## [1.0.5] - 2026-12-03

### Added

- Mock 演示 provider 支持 `write_file`：输入包含 create/write/edit 时发起写文件工具调用，用于本地演示“审批 → 写入 → 工作台变更”的完整链路，不连接任何真实模型。

### Verified

- 浏览器 E2E：新建会话 → 输入 `create file report.md` → 中风险审批卡（`write_file mock-note.txt`，3 行 diff）→ 允许本次 → 文件实际落盘 → 工作台变更列表出现 `mock-note.txt`。
- 手机 390×844 与桌面 1440×900 首屏、工作台文件/变更正常。

### Changed

- 版本测试 22 项通过（新增 Mock 写文件工具调用断言）。

## [1.0.4] - 2026-12-03

### Removed

- 模型页删除本地模型目录（`LocalModelsSection`）、成本与缓存、韧性 Key/回退模型/小模型、模型档案列表与新建档案。
- 高级页删除 runtime replay/updater 开关；MVP 不再提供这两项配置面。
- 前端设置 chunk 从 65.60KB 降到 48.63KB（gzip 15.65KB → 11.66KB）；参与构建模块 383。

### Changed

- 模型页收敛为：Mock 演示开关、Provider、常用预设、Base URL、Model、API Key、API Key 环境变量、推理强度、测试连接。
- 高级页新增“上下文管理”（自动压缩阈值、上下文预算、保留最近原文、历史字符预算、片段上限），ContextMeter 深链不再落到空页。
- 保存载荷删除 `mcp_servers`、`queue_*`、`goal_auto_turns`、模型档案韧性字段、`replay`/`updater`；保留 `context` 与 `hooks`。

## [1.0.3] - 2026-12-03

### Removed

- 删除 Turn 回放（`ReplayModal`）、命令面板回放入口与 `replayOpen/openReplay/closeReplay` 状态。
- `Settings`/`Checkpoints` 打开时不再清理已不存在的回放浮层。

### Kept

- 检查点回滚保留，属于 MVP 安全能力；命令面板只保留“检查点回滚”。
- `RemoteUnlock` 暂留为认证失败兜底，待 1.0.4 再判定。

### Changed

- 主包从 348.37KB 降到 347.90KB（gzip 107.90KB）；ReplayModal chunk 不再产出。

## [1.0.2] - 2026-12-03

### Removed

- 右侧工作台删除 run/web/trace/tasks 四个隐藏分支；只保留“文件 / 变更”。
- 删除 14 个无引用旧组件：Terminal、ExecutionGraph、WorkbenchPanel、MemorySection、SkillsSection、PromptsSection、PluginsSection、KnowledgeSection、WikiSection、AutomationsSection、DebugSection、RemoteSection、QueueSection、McpRegistryModal。
- 工作台类型收窄为 `files | changes`；删除 `terminalOpen`、`graphOpen`、`openTerminal`、`openGraph` 及对应残留。
- 构建产物不再输出 Terminal / ExecutionGraph 的 JS/CSS chunk。

### Changed

- 参与构建模块从 552 降到 386；主包从 375.69KB 降到 348.37KB（gzip 108.01KB）。
- 手机 390×844 与桌面 1440×900 均验证文件树、文件预览、变更 diff 正常。

## [1.0.1] - 2026-12-03

### Removed

- 设置页删除已无入口的旧分支与组件引用：记忆、MCP 市场、Skills、Prompts、插件、知识库、Wiki、项目上下文、自动化、远程、队列、调试。
- 设置页不再提交 Goal 续跑、队列成本/限额、浏览器引擎、MCP 服务器、记忆与项目上下文等隐藏载荷；后端配置保持不变。
- 环境体检从已隐藏的项目页移到“系统 → 高级”，仍可一键检查与修复。

### Changed

- 设置 `SettingsModal` chunk 从 163.85KB 降到 65.52KB（gzip 37.60KB → 15.63KB）。
- 前端参与构建模块从 564 降到 552。

## [1.0.0] - 2026-12-03

### Changed

- **新主版本：MVP 1.0 基线。** 产品面收敛为“对话优先”的本地 Agent：会话、流式对话、模型配置、审批、文件/命令工具、检查点。
- 版本规则改为三档：`1.0.x` 修行为，`1.x.0` 加一个完整能力切片，`x.0.0` 替换一层/一个产品面。
- 许可证为 PolyForm Noncommercial 1.0.0；商用需单独授权。
- 服务器已下线，不再以线上部署作为验收前提；验收改为本地构建 + 浏览器主路径。

### Removed

- VS Code 扩展、`verify_vscode.py`、版本锁测试。
- 旧 `MobileShell`、`BrowserModal`、`FileViewer`、`api/schema.ts`、Orval/OpenAPI 快照。
- GitHub 自动发布、自动合并、镜像、自动部署流水线。

### Docs

- 新增 `docs/mvp/SCOPE.md`（MVP 范围）、`docs/rebuild/VERSIONING.md`（版本规则）、`docs/rebuild/STATUS.md`（清理状态）。
- 新增 L0-L9 分层、模块映射、语言迁移矩阵、积木重建顺序。
