> [English](README.md) | **中文**

<p align="center">
  <a href="https://github.com/badhope/spark/releases"><img src="brand/hero-zh.webp" alt="Spark — 浏览器原生、可自托管的 AI 编程应用" width="100%"></a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/version-1.5.32-ff7a1a?style=flat-square" alt="version">
  <img src="https://img.shields.io/badge/python-3.11.5%2B-3776ab?style=flat-square" alt="python">
  <img src="https://img.shields.io/badge/license-Noncommercial-17130f?style=flat-square" alt="license">
</p>

<p align="center"><strong>对话为第一界面。默认全局自动通过，安全边界仍然生效。</strong></p>

Spark 1.5 是一个浏览器原生、可自托管的 AI 编程应用：同一套 Agent 运行在 Web 工作台、CLI/TUI、桌面壳、IDE 桥接与 ACP/A2A 端点中。它能读写代码、执行命令和测试、查看 diff、回滚一轮、连接 MCP server、加载 Skills 与提示词、使用项目记忆与知识库、生成或编辑图片，也能让手机通过配对设备令牌继续同一工作区。

模型仍走 OpenAI 兼容路径：可以用云端端点、国产模型、本地模型，或显式选择 Mock 演示；它不会把 Mock 伪装成真实模型。

“自动通过”不等于没有边界：deny 规则、保护路径和沙箱仍会拦截危险动作；需要人工确认时，关掉“全局自动通过”即可回到逐项审批。

## 快速开始

```bash
uv sync --python 3.12
uv run spark init          # 填一个 OpenAI 兼容端点和模型
uv run spark web           # 本地打开 127.0.0.1
```

从 Spark 自己的源码目录启动时，工作区会自动切到 `~/SparkProjects`，不会把 Spark 自己的代码交给 Agent；只有明确要开发 Spark 本身时，才显式传 `--workdir .`。

暂时没有 Key？用显式的 Mock 演示，它不会假装在调用真实模型：

```bash
uv run spark web --provider mock --model mock --workdir ~/SparkProjects
# 输入：create file report.md
# 默认全局自动通过：文件直接写入，不弹审批
# 想看审批卡：设置 → Agent 关闭“全局自动通过”，再输入一次
```

## 公网部署的账号模式

设置 `SPARK_AUTH_ENABLED=1`，并用 `SPARK_ADMIN_USER` + `SPARK_ADMIN_PASSWORD` 初始化首个管理员。首次启动会在 `SPARK_HOME/auth.db` 建号；之后改 `.env` 里的密码不会重置已有账号。不开放自助注册，管理员在**我的 → 账号管理**里创建、停用和重置账号。

`admin` 保留完整工作台（文件、终端、浏览器、设置、队列、MCP、Skills、账号管理）。`member` 只有纯对话面：后端默认拒绝全部后台端点，模型看不到任何工具 schema，状态与历史里没有服务器工作目录，也不附加项目指令、MCP 或长期记忆。会话按 owner 隔离，普通账号不能列出、打开、订阅、fork 或删除管理员会话。

角色矩阵、威胁检查和部署证据见 [docs/mvp/VERIFICATION-ACCOUNTS.md](docs/mvp/VERIFICATION-ACCOUNTS.md)。

## 远程接入，不共享管理员密码

在**设置 → 系统 → 远程访问**生成一次性链接与二维码。手机打开 `#pair=<6 位码>` 后，配对码会换成 7 天有效的设备令牌，并从地址栏移除。设备令牌可以对话、审批、取消、切换会话和读取文件；设置、插件、PTY 与配对管理默认仍限本机。可以随时吊销单台设备或停止全部远程访问。租约、审计与 `device_admin` 边界见 [docs/REMOTE.md](docs/REMOTE.md)。

支持自托管部署，见 [docs/DEPLOY_OPS.md](docs/DEPLOY_OPS.md)。账号模式是可选项：只监听回环的单用户部署不需要账号。

## 开发与测试

全量测试需要控制面、办公导出与平台依赖，以及内置浏览器：

```bash
uv sync --python 3.12 --extra dev --extra enterprise --extra office --extra platform
uv run playwright install chromium
uv run pytest -q
```

`playwright` 在 `browser` extra 中；`uv sync` 默认不会安装它。缺浏览器时面板会显示安装提示，不会假装已经打开网页。

## 真实 Provider，不是演示脚本

对话主路径已用外部 OpenAI 兼容端点跑通：模型流式输出、调用 `list_dir`、回填工具结果并给出最终回答。Mock 只保留为离线演示。

<p align="center">
  <img src="docs/mvp/screenshots/desktop-real-external-1.1.1.png" alt="真实 Provider：流式文本与完成的 list_dir 工具调用" width="76%">
</p>

<p align="center">
  <img src="docs/mvp/screenshots/mobile-real-external-1.1.1.png" alt="真实 Provider 在 390×844 视口" width="30%">
</p>

## 内置终端，真实 PTY

工作台有一个真实 shell 页签，不是命令日志。浏览器通过 SSE 消费 PTY 字节流，转发按键与窗口尺寸；后端把 shell 的 cwd 限制在会话工作区内。关闭页签会结束 shell，重新打开则新起一个。

<p align="center">
  <img src="docs/mvp/screenshots/desktop-terminal-1.2.0.png" alt="桌面：内置终端执行真实命令" width="76%">
</p>

<p align="center">
  <img src="docs/mvp/screenshots/mobile-terminal-1.2.0.png" alt="手机：390×844 全屏终端" width="30%">
</p>

## 内置浏览器，和 Agent 共用同一页

工作台里的网页页签是实时 Playwright 视口，不是静态截图。Agent 工具和面板操作同一个 page：地址栏可打开网址或直接输入搜索词；后退、前进、刷新、点击截图坐标、向页面焦点输入文本和回车都经后端转发。页面截图按 revision 轮询，重复的帧不会重复下载。

浏览器启动失败（Playwright 未安装或 CDP 配置错误）时，面板给出安装提示与「重试」；`/api/browser/close` 会先关闭旧 worker，改完配置后不必重启 Spark。桌面、手机头部入口、工具菜单与命令面板都能打开它。

<p align="center">
  <img src="docs/mvp/screenshots/desktop-browser-1.3.0.png" alt="桌面：工作台网页页签打开真实页面，点击与输入均已回显" width="76%">
</p>

<p align="center">
  <img src="docs/mvp/screenshots/mobile-browser-1.3.0.png" alt="手机：390×844 全屏网页视口" width="30%">
</p>

## MCP 服务器，作为完整设置切片接回

设置 → 系统 → MCP 页会列出已配置 server，显示哪些真的启动成功、各自暴露多少工具；启动失败时保留错误原文。可以手动新建（stdio 填命令与参数，远程填 URL、请求头与超时），也可以浏览 MCP Registry：官方 registry 结果、Glama 评分、国内可用性，以及网络不可达时的离线样本。一键加入只负责预填表单，保存后由现有 `McpBridge` 重建连接。

工具 allowlist 用空格分隔的 glob；留空保持“暴露全部工具”的兼容行为，只读工具仍不触发写审批。环境变量与 HTTP 敏感头以 `[REDACTED]` 回显，只有命令或 URL 未变时才恢复原值。

<p align="center">
  <img src="docs/mvp/screenshots/desktop-mcp-1.4.0.png" alt="桌面：MCP 服务器页与已连接状态" width="76%">
</p>

<p align="center">
  <img src="docs/mvp/screenshots/mobile-mcp-1.4.0.png" alt="手机：390×844 MCP 服务器页" width="30%">
</p>

## 1.5 能做什么

- **浏览器原生工作台。** 会话、文件、diff、真实终端与实时浏览器共用一个界面；390×844 与 1440×900 都是正式布局。
- **同一套 Agent，多个入口。** Web、CLI/TUI、桌面壳、IDE 桥接与 ACP/A2A 共用后端；工具与审批不为每个前端各写一套。
- **默认全局自动通过。** 写文件、跑命令直接执行；deny 规则、保护路径与沙箱仍然生效。设置里一个开关就能切回逐项审批。
- **每轮都能回滚。** 检查点同时恢复文件与对话；中断的回合重启后仍可恢复。
- **账号与设备。** `admin` 保留完整工作台，`member` 只有对话面；远程设备用一次性配对码和受限设备令牌接入，不再共享管理员密码。
- **MCP + Skills + 提示词 + 插件。** 不用改核心就能扩展；MCP 工具走 `mcp__server__tool`，插件走 manifest 校验与独立子进程边界。
- **项目记忆与知识库。** 长期记忆、按项目隔离的知识库、会话全文检索与有预算的上下文压缩。
- **会话内图片。** `generate_image` 与 `edit_image` 走 OpenAI 兼容图片接口，产物落在 `.spark/images` 并在工具卡直接渲染。
- **模型选择是配置，不是代码分支。** 18 个 provider 预设加任意 OpenAI 兼容端点；模型档案、推理强度、fallback 与本地模型目录共用一条 loop。
- **可观测、有边界。** 审批、沙箱、检查点、OTel trace/metric、成本账本、队列、回放、回合预算与循环护栏都是运行时的一部分。

<p align="center">
  <img src="docs/mvp/screenshots/desktop-cleanup-1.0.8.png" alt="默认全局自动通过：write_file 直接完成" width="76%">
</p>

<p align="center"><sub>桌面：输入写文件任务后直接执行，不再弹审批；工作台仍能看到变更。</sub></p>

## 默认自动，不等于没有边界

<p align="center">
  <img src="docs/mvp/screenshots/desktop-agent-1.0.8.png" alt="Agent 设置里的全局自动通过开关" width="76%">
</p>

“全局自动通过”是 Agent 页唯一的执行权限开关。开启后所有工具调用直接执行；关闭后写文件与命令逐项审批。审批卡没有消失，只是不再挡在默认路径上。

真正的安全边界留在下面三层：deny 规则、保护路径、沙箱。自动通过不会绕过它们。

<p align="center">
  <img src="docs/mvp/screenshots/mobile-cleanup-1.0.8.png" alt="手机会话：自动执行后的工具结果" width="30%">
</p>

## 当前边界

Spark 1.5 比 1.4 MVP 覆盖更多能力，但不把未完成的集成写成既成事实：

- 外部真实 Provider 已用 OpenAI 兼容端点跑通：流式回复、工具调用与最终回答。带配额、计费与区域网络的商业账号仍需单独验收。
- UI 回归目前以 Chromium/Edge 为主，Firefox/Safari 门禁与真机手机验证仍未完成。
- 浏览器面板只做单页视口；多标签、下载管理、DevTools 与录制回放不在本版本。
- 远程设备是受限凭据，不是完整账号 SSO；`device_admin` 是限时授权，shell、PTY 与配对管理仍限本机。
- 运行时保持模块化单体：`core/graph` 是唯一控制流真相源，`domain` / `ports` 负责边界；不再保留第二套未接线的应用服务层。
- 桌面/手机原生壳与多租户云隔离属于产品路线，不是已完成的声明。

## 版本节奏

- `1.0.x` — patch：删死面、收紧 MVP、修行为。
- `1.2.0` — minor：接回内置终端这一完整切片。
- `1.3.0` — minor：接回内置浏览器这一完整切片。
- `1.4.0` — minor：接回 MCP 服务器管理与 Registry 一键加入。
- `1.5.x` — minor：账号、远程配对、图片生成/编辑、钥匙串托管密钥、模型预设与 LangGraph 控制流收口。
- `2.0.0` — major：换一层或换一个产品面。

规则见 [`docs/rebuild/VERSIONING.md`](docs/rebuild/VERSIONING.md) 与 [`docs/FEATURES.md`](docs/FEATURES.md)。验收见 [`docs/mvp/VERIFICATION-1.5.32.md`](docs/mvp/VERIFICATION-1.5.32.md)。

## 安全与许可证

写操作走沙箱，保护路径保持保护，失败回合可回滚；默认自动通过仍受 deny 规则约束。源码按 **PolyForm Noncommercial License 1.0.0** 提供；商用需单独授权，见 [`COMMERCIAL-LICENSE.md`](COMMERCIAL-LICENSE.md) 与 [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md)。
