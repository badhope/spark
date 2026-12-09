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
