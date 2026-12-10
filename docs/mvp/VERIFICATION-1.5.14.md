# Spark 1.5.14 验收记录

日期：2026-12-09
基线：`bc32c67`（`5ecd5b8` 全仓审计 + 2026-12-09 架构与文档收口）
版本：`1.5.14`
范围：账号/远程配对、图片生成与编辑、密钥托管、模型预设、LangGraph 控制流、README 对外口径、`app` 层退役与前端 i18n 收口。

## 已完成

- **账号模式**：`admin` / `member` 权限边界、owner 会话隔离、管理员账号管理；设备令牌可通过 `/api/auth/me` 进入 member 壳，但不会提升为账号 principal。
- **远程配对**：`#pair=<6 位码>` 优先进入配对页，不再先被登录页拦截；配对成功后清 fragment、保存设备令牌并 reload。
- **图片工具**：`generate_image` / `edit_image` 走 OpenAI 兼容图片接口；输入图限制在工作区/额外目录内的 PNG/JPEG/WebP，单文件 ≤20MB，输出落 `.spark/images` 并由工具卡渲染。
- **密钥托管**：系统钥匙串可用时配置只存 `keyring://` 引用；容器/CI 回退明文 + 0600。
- **控制流**：`core/graph`（LangGraph）是唯一控制流真相源；`app/agent` 已不存在。
- **架构收口**：删除 5 个无生产调用的 `spark.app` 服务与 module-level skip 测试；保留 `domain` / `ports`；`scripts/replay_golden.py` 只保留真实网关 `--via` 回放。
- **对外文档**：README / README_zh 从 1.4 MVP 口径更新到 1.5.14，移除“远程配对、图片、账号等不在本版本”的旧声明；补当前边界与 `VERIFICATION-1.5.14` 链接。
- **i18n**：`RemoteUnlock` 全部中文文案迁入 `i18n.ts`；构建门禁 773 keys / 721 `t()` 调用，无硬编码中文 UI。

## 2026-12-09 增量收口（钩子配置 / 安全审计 / 交付账本）

> 以下为同一 `1.5.14` 发布线的后续增量；未改版本号，生产镜像 tag 仍为 `spark:1.5.14-accounts`。

- **钩子配置页**：设置→系统→钩子读取 `GET /api/hooks`，新增/编辑/删除与静态干跑走 `POST /api/hooks`；写操作仅本机，`device_admin` 拒绝，agent 忙返回 `409`；权限页旧的双写编辑器已移除，仅保留跳转入口。
- **安全审计**：`GET /api/audit` 返回脱敏记录，默认 200、最大 1000，未开启审计时明确返回 `enabled=false`；高级页可刷新、展开到 200 条并导出 JSONL，不暴露日志路径。顶栏显示当前审批模式徽章，失败工具块自动展开并在消息头保留工具/失败摘要。
- **交付账本**：桌面工作台增至第 7 个 tab“交付”，手机壳顶部新增「交付账本」入口并打开全屏页，两端复用同一面板；读取当前工作区最近 50 条 `GET /api/deliveries`，展示变更文件、验证证据、审批、成本、隐私回执与检查点；支持导出 Markdown，以及接受/拒绝时调用 `POST /api/deliveries/update` 并保留证据。只读展示，不重跑测试，不自动提交 Git。
- **移动端补口**：390×844 下顶部入口不溢出，交付全屏页可打开、刷新、导出、接受/拒绝并关闭；移动端专用紧凑标题条，避免与全屏页标题重复。
- **验证**：桌面切片全量 `pytest -q` **2212 passed / 17 skipped / 3 warnings / 822.76s**；移动端补口后 `test_ui_browser.py` + `test_ui_a11y.py` **23 passed**（含 390×844 无横向溢出检查）。前端 `tsc`、ESLint、i18n 970 keys、`npm run build`；`mypy src` 304 files、`ruff check src tests scripts`、`PYTHONPATH=src lint-imports` 9 kept、`arch_map.py --check`、`gen_api_types.py --check`、`check_file_sizes.py` 通过。
- **部署**：2026-12-09 交付账本桌面切片 job `1796823248402`、移动端补口 job `1796826693300` 先后部署成功，生产前端最终为 `assets/index-DRNGA6GQ.js` / `assets/index-ZuOx7lgp.css`，容器 `spark` `healthy`，镜像 `spark:1.5.14-accounts`；未登录访问 `/api/audit` 与 `/api/deliveries` 均为 `401`。

## 2026-12-09 增量：任务队列总览

- **入口与数据**：交付页同时读取 `GET /api/queue` 与 `GET /api/deliveries`；队列状态走已有的轻量 `queue.status()`，展示暂停状态、queued/running/ok/failed 计数和最近 5 条任务（含状态、重试次数、时间），不额外触发工作台快照的 git/隐私扫描。队列接口失败只牺牲队列区块，不影响交付账本列表，避免一个接口失败拖垮整页。
- **产品语义**：交付账本不再只是“完成后的回执”，而是任务队列和待审交付的统一入口；待审数量显示在标题栏，任务行保留与交付记录关联的入口标记。没有队列任务时明确提示去设置→队列入队，不显示假数据。
- **移动端**：390×844 打开交付全屏页可见队列区块、三条排队任务和待审交付，`scrollWidth=clientWidth=390`，无横向溢出；关闭按钮和工具栏不被队列区块挤出。
- **手工核验**：本地 1920×993 与 390×843 实际打开交付页；桌面与移动端均显示 `任务队列 / 已暂停 / 排队 3 · 运行 0 · 完成 0 · 失败 0`、三条排队任务和一条待审交付，未出现横向溢出。
- **测试**：`tests/test_workbench.py` 新增队列任务到交付记录的关联断言；`tests/test_ui_browser.py::test_delivery_panel_shows_queue_tasks` 先暂停队列、创建 `UI 队列任务`，再从工作台打开交付页，断言任务队列区块显示“排队”“已暂停”和任务标题。定向回归 **9 passed / 15.83s**（含七页签与移动端交付用例）；UI + a11y + 完整交互全量 **28 passed / 140.06s**；全量 `pytest -q` **2215 passed / 17 skipped / 3 warnings / 738.54s**。
- **构建**：`npm run build` 通过，i18n **985 keys / 906 `t()`**；生产资源见下方部署记录。
- **部署**：2026-12-09 job `1796830013163` 成功；生产入口为 `assets/index-D4Cnj2vq.js` / `assets/index-Cu_Fu7Kn.css`，bundle 内可检出 `api/queue`、`任务队列`、`交付账本`；容器 `spark` `healthy`、镜像 `spark:1.5.14-accounts`；未登录 `/api/queue` 与 `/api/workbench` 均返回 `401`。生产登录页可正常渲染；登录态下的交付页尚未手工点击验收（当前浏览器没有管理员会话）。

## 2026-12-10 增量：队列端到端与数字检查点修复

- **真实队列链路**：本地以 `mock` provider、`full-auto` 审批启动服务，队列创建任务 `b85a25e…`（prompt 含 `write`）；worker 自动建独立会话、执行 `write_file`、写入 `mock-note.txt`，任务状态变为 `ok`，交付记录自动生成 `review`，含 1 个变更文件、1 条 `write_file` 审批记录和检查点。
- **实际 UI 验收**：工作台交付页显示 `排队 0 · 运行 0 · 完成 1` 与“交付”关联标记；展开交付详情不再报错，显示 `#1` 检查点、变更文件与审批；点击“接受”并在确认框确认后，标题栏变为 `已接受`，API 回读状态为 `accepted`，证据保留。
- **发现的真实缺陷**：队列交付的 `checkpoint_id` 来自 SQLite 检查点表，是整数 `1`；前端 `DeliveryRow` 只声明 `string | null`，展开详情调用 `slice()` 触发错误边界。已把类型改为 `string | number | null`，渲染统一 `String(checkpoint_id)`，并给交付卡片增加稳定 `data-testid`。
- **回归**：`tests/test_deliveries_api.py` 新增数字检查点保存/读取断言（4 passed / 3.12s）；`test_ui_browser.py::test_queued_task_creates_delivery_and_accepts` 真跑队列任务、打开详情、确认无错误边界并接受交付（1 passed / 14.56s）。
- **构建**：`npm run build` 通过，该轮入口 `assets/index-CGISgxV1.js` / `assets/index-Cu_Fu7Kn.css`；生产部署见下方记录。

## 2026-12-10 增量：任务详情与交付联动

- 交付页任务行改为可展开详情：直接展示任务指令、执行结果或失败原因、工作目录、会话 ID、完成时间与任务成本；不再只有一行状态。
- 关联交付从静态标记变为“查看交付”动作：点击后定位并展开同一会话的交付记录，可继续导出、接受或拒绝，队列到账本形成一条可点击的链路。
- 移动端 390×844 同步验证：任务详情在交付全屏页展开后无横向溢出；空态、关闭与既有交付操作未回归。
- 新增 UI 断言：桌面队列任务展开后可见 prompt/工作目录/会话，并通过“查看交付”打开待审交付；新增移动端任务详情布局测试。API + UI 定向回归 **34 passed / 246.25s**。
- **构建**：`npm run build` 通过，本轮入口 `assets/index-DFkmYiSs.js` / `assets/index-B0bMSPOH.css`。
- **生产**：部署 job `1796839189497` 成功；入口已切到 `assets/index-DFkmYiSs.js`，容器 `spark healthy`；未登录 `/api/queue`、`/api/workbench` 仍为 401。

## 2026-12-10 生产登录态与队列端到端

- 管理员 `badhope` 凭据轮换后旧会话失效；生产登录 `POST /api/auth/login` 返回 200，`role=admin`，`/api/auth/me` 返回 200。
- 登录态读取：`/api/deliveries` 返回 12 条待审交付；`/api/workbench` 返回 200，包含 `queue / tasks / deliveries / review`；`/api/queue` 当时无任务。
- 真实队列任务 `f450a35f9f5c`：写入 `production-queue-check-1796859658.txt`，任务状态 `ok`；自动生成交付，`checkpoint_id` 为整数 `1`，1 条审批，导出接口 200；调用接受接口后最终状态 `accepted`。
- 生产上数字检查点与“队列→交付→接受”链路已有真实数据闭合；交付页 UI 由同构建的本地 1920 与 390×844 截图和浏览器 E2E 覆盖。


## 2026-12-10 增量：移动端任务详情可读性

- 390×844 手机上把任务详情正文从 10.5px 提到 12px，元信息从 9.5px 提到 10.5px，任务标题提到 12px；桌面端保持原字号。
- 队列计数在手机端改为独立一行右对齐，避免“完成 N / 失败 N”被右侧裁掉；长时间戳和超长标题仍按单行截断，不产生横向滚动。
- 用超长标题和 60+ 字长指令重跑 `test_mobile_task_detail_keeps_layout`，展开详情后 `scrollWidth` 仍不超过 390 视口；另跑空态测试 `test_mobile_delivery_ledger_opens`，两条均通过（2 passed / 17.31s）。
- 截图：`/tmp/spark-task-detail-mobile-long.png`（真实 390×844 渲染，任务详情展开、队列计数两行、长指令换行、无横向溢出）。
- **构建**：`npm run build` 通过，本轮入口 `assets/index-6-hSbScl.js` / `assets/index-CiaQtC5b.css`。
- **生产**：部署 job `1796860218129` 成功；生产入口已切到同一对资源，容器 `spark healthy`；未登录 `/api/queue`、`/api/workbench` 均为 401。


## 2026-12-10 增量：移动端其他页面巡检

- 巡检范围：移动端首页/对话、会话抽屉、新建会话空态、设置（模型/Agent/记忆/知识库/展示/权限）、终端、网页、交付账本、交付确认弹窗、登录页，统一 390×844 视口。
- 修复设置页在手机上仍保留桌面式 `p-4` 模糊边：移动端改为全宽 390，桌面 `sm` 以上保持原弹窗边距；演示模式状态卡改为标题在上、按钮通栏在下，“当前：Mock 展示模式”不再被截成省略号。
- 设置页内容底部留白从 `pb-10` 提到 `pb-24`，滚动到底部时「模型档案 / 高级设置」最后一张卡不再被固定保存栏遮住。
- 交付卡操作栏在手机端拆成两行：审批/成本/检查点一行，导出与接受/拒绝一行；拒绝按钮不再被挤到第二行单独悬挂。
- 自动化：移动端任务详情、交付空态、设置全宽三条 UI 用例 **3 passed / 16.05s**；设置控件往返 **8 passed / 115.91s**；桌面队列接受链路仍通过。
- 截图：`spark-mobile-session-drawer.png`、`spark-mobile-settings.png`、`spark-mobile-delivery-actions.png`。
- **构建**：`npm run build` 通过，本轮入口 `assets/index-C5Tu3HGa.js` / `assets/index-D2oHGe9V.css`。
- **生产**：部署 job `1796862102156` 成功；生产入口已切到同一对资源，容器 `spark healthy`；未登录 `/api/queue` 仍为 401。管理员登录态复核 `/api/auth/me`、`/api/queue`、`/api/deliveries` 均为 200。

## 自动化验证

| 检查 | 结果 |
| --- | --- |
| `ruff check src tests scripts` | 0 |
| `mypy src/spark --ignore-missing-imports` | `Success: no issues found in 301 source files` |
| `bandit -r src/spark -ll -ii -c bandit.yaml` | 0 issues |
| `PYTHONPATH=src lint-imports` | 9 contracts kept / 0 broken |
| `scripts/arch_map.py --check` | OK |
| `scripts/gen_api_types.py --check` | 同步 |
| `npm run lint -- --max-warnings=0` | 0 warning |
| `npm run build` | 通过，5.29s |
| i18n gate | 773 keys aligned / 721 `t()` resolved |
| `tests/test_domain_ports.py --cov=spark.domain --cov-fail-under=60` | 5 passed / 94.83% |
| 账号、远程、路由与安全定向测试 | 113 passed / 96.06s |
| 非 UI 全量（删除 app 层 + README 版本门禁后） | **2149 passed / 17 skipped / 606.06s** |
| UI 全量（6 个 `test_ui_*` 文件） | **32 passed / 225.37s** |

## 手工核验

- 登录入口：账号模式下未认证访问返回登录页；设备令牌访问 `/api/auth/me` 返回 `authenticated: true`、`role: member`、`source: device`。
- 配对入口：`#pair=000000` 会渲染「连接到工作区」配对页，不触发业务状态探测；合法配对码由后端一次性兑换。
- 密钥托管：`SPARK_SECRET_STORE=auto|keyring|file` 三种策略均有测试；无钥匙串时回退文件权限 0600。
- 图片工具：`edit_image` 的 PNG 遮罩上传、路径越界拒绝和工具卡渲染均有回归测试。
- 部署：2026-12-09 用 `bc32c67` 重建生产镜像 `spark:1.5.14-accounts`，容器 `spark` healthy；生产前端产物为 `index-C9zgLiSb.js`。
- DNS：`spark.badhope.top` 的 A 记录指向 `111.230.73.127`，DNSPod 记录 600 秒 TTL；`getent ahostsv4` 与 HTTPS 访问均通过。
- HTTPS：`https://spark.badhope.top/` 返回 200，证书由 Let's Encrypt 签发、CN 为 `spark.badhope.top`、有效期至 2027-03-03。
- 管理员登录：容器内 `POST /api/auth/login` 返回 200，生产管理员密码与 `auth.db` 一致。

## 边界

- UI 回归仍以 Chromium/Edge 为主；Firefox/Safari 与真机手机未纳入本次门禁。
- 远程设备是受限凭据，不是完整账号 SSO；`device_admin` 为限时授权，shell、PTY、配对管理仍限本机。
- 非 UI 与 UI 套件分两次 pytest 进程执行；没有把两者混在同一个完整套件单进程里跑。
- `api-types.ts` 已消费 `CheckpointRow`；`ModelProfile` / `SessionRow` 等手写运行时类型比 OpenAPI 合同更完整，暂不强行替换为可选字段，避免用生成契约弱化 UI 类型。
- 生产域名、DNSPod 解析与管理员登录已在 2026-12-09 复核通过；后续部署仍需按 `VERIFICATION` 记录重新验证，不要用版本 tag 代替实测。

## 2026-12-10 增量：能力链路补测与两处真实缺陷

- **审批拒绝**：本地 `suggest` 会话触发 `write_file`，SSE 发出 `approval_needed`；在手机 390×844 打开审批卡后通过 `/api/approval` 回 `deny` 并附原因。工具结果为 `approved=deny`，文件 `approval-ui-probe.txt` 未生成，历史保留 `denied by user` 回执。
- **检查点回滚**：真实写入 `checkpoint-probe.txt` 生成检查点；把文件改脏、额外创建 `checkpoint-extra.txt`、再追加一轮对话后回滚。结果 `restored_files=26`、`removed_new_files=1`、`removed_messages=2`，文件恢复原文、额外文件被清理、后续两条消息被删除。
- **图片生成**：通过会话内 `generate_image` 工具实际调用本地 OpenAI 兼容 `/images/generations` 桩端点，落盘 512×512 PNG，工具卡在手机 390×844 可展开预览。桩端点只验证链路与渲染，真实图片质量仍取决于用户配置的图片模型。
- **联网搜索**：`web_search` 实际走 Bing 返回 3 条结果（`spark.apache.org` 等），`fetch_page` 对 `https://example.com/` 返回标题 `Example Domain`。
- **MCP**：本地 stdio MCP server `probe` 注册为 `mcp__probe__echo`，会话内调用返回 `MCP-ECHO:mobile-probe`。
- **知识库**：导入 `knowledge-probe.md`（唯一标记 `SPARK-KB-PROBE-7319`），`/api/knowledge` 检索命中；`AgentLoop._knowledge_context` 实际返回 `<knowledge_base>` 注入块，包含该片段。
- **发现的缺陷 1**：`generate_image` / `edit_image` 未归入 `WRITE_TOOLS`，`full-auto` 下仍走 `prompt` 分支，而 full-auto 按设计不安装 approver，结果每次图片生成都以 `no approver` 拒绝。修复后 `suggest/auto-edit/full-auto` 分别为 `prompt/allow/allow`，并补 `test_image_tools_follow_write_approval_semantics`。
- **发现的缺陷 2**：历史重载后工具结果以 JSON 字符串持久化，`ToolBlock.imageUrlsOf` 只接受对象，导致已展开的图片卡退化成原始 JSON、图片不渲染。修复为先尝试 `JSON.parse` 字符串；390×844 重载后 `img.naturalWidth=512`，生成图正常显示。
- **回归**：`test_policy.py` + `test_tools_image.py` + `test_knowledge.py` + `test_mcp.py` **54 passed / 3.21s**；审批/检查点定向 **12 passed / 2.92s**；移动端任务详情/设置/交付三条 UI **3 passed / 14.32s**；`npm run build` 通过，本轮入口 `assets/index-Di42DZbs.js` / `assets/index-D2oHGe9V.css`。
- **生产部署**：job `1796864209380` 成功；生产入口 `assets/index-Di42DZbs.js` / `assets/index-D2oHGe9V.css`，容器 `spark` 为 `healthy`；`https://spark.badhope.top/` 返回 200。

### 2026-12-10 能力补测续：审批允许、图片编辑与历史预览回归

- **审批允许**：同一 390×844 审批卡点「允许本次」，工具状态从「等待授权」变为「完成」，`approval-ui-probe.txt` 实际写入 `should-not-write`，历史回读 `approval=allow`、`ok=true`。
- **图片编辑**：`edit_image` 实际向本地 `/images/edits` 桩端点提交 multipart（`image=source.png`），返回 64×64 PNG 并落盘，`payload.source=source.png`；桩端点只验编辑链路，不证明真实模型画质。
- **回归用例**：新增 `test_mobile_image_tool_card_keeps_preview_after_history_reload`，先写入一条历史 JSON 工具结果和真实 PNG，再在 390×844 重载页面展开 `generate_image`，断言 `<img>` 数量为 1 且 `naturalWidth > 0`，防止图片预览再次退化为原始 JSON（1 passed / 5.02s）。

### 2026-12-10 移动端内置浏览器真实视口

- **问题**：手机网页页签此前一直按 Playwright 默认 `1280×800` 桌面视口截图再缩到 390 宽，页面文字约 4–6px，等于看缩略图。
- **实现**：新增 `POST /api/browser/viewport`，复用 `browser_viewport` 的 320–3840 宽/240–2160 高夹取与快照重绘；`BrowserPanel` 在 390 手机首次打开网页页签时自动切到 `390×700`，并在状态条提供「桌面视图 / 手机视图」往返按钮。只自动切换一次，用户切回桌面后不再抢回，避免和 agent 操作打架。
- **实测**：390×844 打开 `https://example.com/`，状态条显示「桌面视图」，`/api/browser/state` 回读 `viewport=390×700`；点按钮切回 `1280×800`，再切回 `390×700`。截图 `spark-browser-mobile-390.png`。
- **回归**：新增 `test_mobile_browser_auto_uses_mobile_viewport`（本地 `file://` 页面，390 自动视口 + 切回桌面断言，1 passed / 8.54s）；`test_browser.py` 21 passed / 23.15s；壳层 UI 1 passed / 5.29s。
- **构建**：`npm run build` 通过，995 i18n keys；入口 `assets/index--xYf6dPf.js` / `assets/index-D2oHGe9V.css`。
- **生产**：job `1796865314030` 成功；生产入口 `assets/index--xYf6dPf.js`，`https://spark.badhope.top/` 200；未登录 `POST /api/browser/viewport` 返回 401。
