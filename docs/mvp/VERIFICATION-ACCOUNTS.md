# Spark 账号登录与角色隔离验收记录

日期：2026-12-04
范围：把原先的单用户本机智能体改成「服务器后台 + 前端账号登录 + 管理员/普通账号角色隔离」。
不改域名、不改 Caddy，沿用 `https://spark.badhope.top` 与 `/opt/spark` 部署目录。

## 目标

- 公网访问必须先看到账号登录页，而不是直接进入工作台。
- 普通账号（`member`）登录后只能进行纯对话：会话列表、对话、停止/重试、退出登录。
- 管理员账号（`admin`）保留编程、终端、浏览器、文件、设置、队列、MCP、账号管理等全部后台能力。
- 权限必须在后端默认拒绝，不能只靠前端隐藏按钮。

## 账号与凭据

- 标准库 SQLite，库文件 `SPARK_HOME/auth.db`，部署卷内为 `/home/spark/.spark/auth.db`。
- 密码哈希：`hashlib.scrypt`（n=2^14, r=8, p=1），随机盐，恒定时间比较。
- 登录成功发 opaque token：数据库只保存 token 的 SHA-256；Cookie 为 `HttpOnly; Path=/; SameSite=Lax; Max-Age=604800`，HTTPS 下追加 `Secure`。
- 会话 7 天过期；登出、改密、停用账号会吊销会话；登录成功会轮换浏览器里旧的会话 Cookie。
- 写请求要求 `X-Spark-CSRF`，Cookie 认证的 POST 没有该头直接 403；登录接口豁免（登录本身用同源检查与失败限流）。
- 登录失败按 `IP + 用户名` 计数：15 分钟窗口内 5 次失败锁定 5 分钟；用户名不存在也走固定 dummy scrypt，降低枚举时序差异。容器里 Caddy 的连接来自 Docker 私网网关，因此仅对 loopback/RFC1918 私网 peer 信任 `X-Real-IP`，避免所有公网登录共用一个限流桶，也避免直连者伪造该头。
- 不开放自助注册。管理员通过环境变量初始化首个账号，之后在「我的 → 账号管理」创建、停用、启用、重置密码。
- 密码策略：用户名 3–32 位字母/数字/点/下划线/连字符；密码至少 10 位。2026-12-04 管理后台已把 `badhope` 与 `demo` 重置为用户指定的 10 位密码，并吊销旧会话；短于 10 位的密码仍被策略拒绝。

## 角色矩阵（后端事实）

| 能力 | admin | member |
| --- | --- | --- |
| 登录 / 当前账号 / 改自己密码 | 允许 | 允许 |
| 会话列表 / 历史 / 会话事件流 | 仅自己的 | 仅自己的 |
| 新建 / 切换 / 改名 / 归档 / 置顶 / fork / 删除会话 | 仅自己的 | 仅自己的 |
| 对话 / 停止 / 审批 / 追问回答 | 允许 | 允许 |
| 文件树、文件读写、shell、PTY | 允许 | 403 |
| 浏览器状态与操作 | 允许 | 403 |
| 设置、模型、插件、MCP、Skills | 允许 | 403 |
| 队列、远程设备配对、管理端点 | 允许 | 403 |
| 管理员账号管理 | 允许 | 403 |

实现位置：

- `src/spark/web/accounts.py`：用户表、会话表、登录失败表、密码/令牌/限流。
- `src/spark/web/_handlers_auth.py`：`/api/auth/me`、`/api/auth/login`、`/api/auth/logout`、`/api/auth/password`、`/api/admin/users`。
- `src/spark/web/routes.py`：统一 principal 解析、member 读写白名单、CSRF、401/403、状态脱敏。
- `src/spark/store.py`：`sessions.owner_id`（v9 迁移，存量会话归 `admin`），列表与 fork 按 owner。
- `src/spark/web/state.py`：按 owner 的当前会话指针、member runtime、纯对话系统提示、空工具面、无 MCP、无进程级长期记忆。
- `src/spark/core/context.py` + `src/spark/config.py`：`chat_only` 模式只发送纯对话系统提示，不附加 Workdir、环境、repo map、Skills、子代理、AGENTS.md。

## 普通账号的纯对话执行面

- `AgentLoop` 构造后把 `registry.tool_allowlist` 设为空集合；`ToolRegistry.schemas()` 修复了空集合被当成「未设置」的 bug，模型看不到任何工具 schema。
- 系统提示固定为纯对话助手，明确没有文件、终端、浏览器、服务器工具，不声称读取/执行了任何东西。
- `chat_only` 还剥掉工作目录、环境探测、仓库地图、项目指令与 Skills，避免把服务器结构喂给普通账号。
- member 不能改模型、审批、沙箱、设置；模型由服务端固定。
- member 的斜杠命令在前后端都被关闭；`@` 文件补全与「联网搜索」开关不再显示。输入区提示、空态建议切换为纯对话文案。
- member 不注册 MCP，不写全局长期记忆。

## 会话隔离

- `sessions` 增加 `owner_id TEXT NOT NULL DEFAULT 'admin'` 和索引；旧库启动时自动迁移，存量会话全部归 `admin`。
- `admin` 的 owner 为 `admin`，`member` 的 owner 为 `user:<id>`。
- 管理员与普通账号的会话列表、当前会话、历史、SSE、审批、取消、删除、归档、置顶、fork 均按 owner 校验。
- 管理员默认只看到自己的会话，不默认读取普通账号会话；普通账号即使显式传别人的 session_id 也返回 404。
- 多账号同时在线时不再共用全局 `state.session_id`；member 使用各自 owner 指针与 runtime，避免互相切会话。
- 服务重启时 `reuse_latest=True` 只从 `owner_id="admin"` 的会话中取最新一条；管理员当前指针、`owner_session_id("admin")` 与 `switch_session` 都会拒绝 member 会话。线上曾出现重启后 admin `/api/status` 指向 member 会话的回归，已修复并重新部署。

## 前端

- 新增 `LoginPage`：未登录/探测中只显示登录页；登录成功重载页面，重新拉 status/sessions/history。
- 新增 `authStore` 与 `UserAdminPanel`；`ProfilePage` 显示账号、角色、「修改密码」「退出登录」。
- member 隐藏终端、浏览器、右栏、设置、命令面板、header 工具菜单、工作目录、模型费用、工作台开关；管理员保留完整工作台。
- 截图：
  - `docs/mvp/screenshots/desktop-login-accounts.png`
  - `docs/mvp/screenshots/desktop-admin-accounts.png`
  - `docs/mvp/screenshots/desktop-member-chat-accounts.png`
  - `docs/mvp/screenshots/desktop-member-profile-accounts.png`

## 部署配置

`deploy/spark/.env`（不进 git）：

```dotenv
SPARK_PUBLIC_URL=https://spark.badhope.top
SPARK_AUTH_ENABLED=1
SPARK_ADMIN_USER=badhope
SPARK_ADMIN_PASSWORD=<首次启动写入；部署后已按要求重置为 10 位密码，实际值不在仓库记录>
```

首次启动且 `auth.db` 无用户时创建管理员；之后改 env 密码不会重置已有账号。首个管理员创建后建议在「我的 → 修改密码」再换一次密码。

## 本地验证

- 账号/权限/纯聊天/legacy：`tests/test_web_accounts.py` 4 passed（含 isolated 会话越权 403、member 空工具面、系统提示不含工作目录、重启管理员指针不落入 member、Caddy 后真实客户端 IP 限流）。
- 账号与安全合并回归：`tests/test_web_security_hardening.py` 等 74 passed、2 skipped。
- 工具面回归：`tests/test_tool_preset.py` 空 allowlist 缓存测试通过。
- 前端：`npm run build` 通过；i18n 550 keys aligned，510 个 `t()` 全解析。
- 完整后端测试见下方「发布闸门」。

## 发布闸门

- 完整后端 + UI 测试（2026-12-04，不再改动前端、无额外浏览器负载）：`2039 passed, 16 skipped, 17 warnings in 644.82s`，退出码 0。
- 前端：`npm run build` 通过；i18n 550 keys aligned，510 个 `t()` 全解析。
- 线上：`spark:1.4.0-accounts` healthy；匿名、管理员、member、跨 owner、member 实际聊天、Cookie 安全属性、重启后管理员指针均已复验。
- 单独失败复跑不再存在；上一轮全量中的 2 个 UI 超时是浏览器资源竞争导致的偶发，关闭多余标签后本轮全绿。

## 线上验证（https://spark.badhope.top）

部署镜像：`spark:1.4.0-accounts`，容器 `spark` healthy；Caddy 未改动。

匿名为：

- `GET /api/auth/me` -> `{"authenticated": false, "auth_enabled": true}`
- `GET /api/status` -> 401

管理员 `badhope`：

- 登录 200，`role=admin`
- `Set-Cookie` 同时包含 `HttpOnly`、`Secure`、`SameSite=Lax`
- `/api/status` 200，`role=admin`，带 `session_id` 与真实 `workdir`
- `/api/config` 200，provider `openai_compat`，model `glm-4.5-flash`，`has_api_key=true`

普通账号 `demo`（由管理员后台创建，role=member）：

- 登录 200，`role=member`
- `/api/status` 200，响应仅 `context/display/model/role/session_id/session_tokens/user`
- `/api/config`、`/api/fs/tree`、`/api/browser/state`、`/api/shell`、`/api/settings`、`/api/admin/users`、`/api/commands`、`/api/queue` 全部 403
- `/api/sessions` 的 `workdir` 全部为空字符串
- 实际 `/api/chat` 200（31 个事件），回复 `ok`，说明纯对话链路可用
- 管理员访问 member 的 `/api/sessions/<id>/pending` -> 404
- member 用 admin 的 session_id 访问 `/api/status` -> 404
- 管理员当前会话 `4ff7df6f26f7`、member 会话 `524eea295b57` 互不可见

浏览器实测：

- 未登录打开 `https://spark.badhope.top` 显示登录页（`desktop-login-accounts.png`）
- `badhope` 登录后进入完整工作台，终端/浏览器/设置/工作台入口都在
- `demo` 登录后没有终端/浏览器/设置/命令面板/联网搜索，空态是纯对话建议，输入框为普通聊天提示（`desktop-member-chat-accounts.png`）
- member 「我的」页只有账号、外观、语言、改密、退出；无运行信息与账号管理

部署前备份：

- 旧源码 `/opt/spark/src.bak-accounts-20261204-085242`
- 旧部署 `/opt/spark/deploy/spark.bak-accounts-20261204-085242`
- 数据卷 `/opt/spark/backups/spark-home-20261204-085303.tar.gz`
- 旧镜像 `spark:1.4.0` 保留，可回滚
