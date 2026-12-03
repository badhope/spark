# CP-02 MCP 工具网关 v1 验收记录

日期：2026-12-03
分支：`mvp/1.0`
范围：补齐 1.4.0 留下的三个缺口——内置精选、审计事件、冷启动 p95；不改 MCP 工具调用协议。

## 已完成

### 1. 内置精选 10 个（CP-03 追加后 11 个）

旧 0.x 设置页硬编码的 8 个预设全部迁回后端 `src/spark/mcp_registry.py`，另补 `time`、`fetch` 两个无需 API Key 的本地 stdio server，合计 10 个；CP-03 追加 `serena` 后为 11 个：

```text
playwright            浏览器自动化
playwright-extension  已登录标签页复用（默认只读白名单）
chrome-devtools       Chrome 调试 / 性能
git                   只读 Git 查询
sequential-thinking   结构化思考
memory                本地知识图谱
repomix               仓库打包（沙箱模式）
markitdown            办公文档转 Markdown
time                  时间与时区换算
fetch                 网页转 Markdown
serena                符号级代码检索/编辑（CP-03 追加）
```

- `GET /api/mcp/registry/search?q=` 空查询不再访问外网，直接返回 `source=builtin` 的精选（CP-03 后 11 条）；Registry 冷启动 25s+ 不再阻塞设置页首屏。
- 输入关键词后仍走官方 registry + Glama；匹配的精选置顶，网络失败时精选和离线样本都在。
- Web 弹窗给精选加「内置精选」徽标；`spark mcp add <name>` 可直接添加，`--readonly` 使用条目声明的只读工具，而非粗暴的 `"*"`。
- 一键加入只预填表单，不自动拉起 npx/uvx 进程。

### 2. MCP 审计事件

`spark.audit` 新增并接入 5 类事件，仍遵守“默认关闭、失败不打断调用”的既有边界：

| 事件 | 触发点 | 记录字段 |
| --- | --- | --- |
| `mcp_settings_changed` | `/api/settings` 写 `mcp_servers` | `servers` / `added` / `removed` |
| `mcp_server_started` | 单个 server 握手并枚举工具成功 | `server` / `transport` / `tools` |
| `mcp_server_failed` | 握手失败或超时 | `server` / `transport` / `error` |
| `mcp_tool_called` | 每次 MCP 工具调用结束 | `server` / `tool` / `ok` / `duration_ms` |
| `mcp_tool_denied` | 调用路径复核 allowlist 拒绝 | `server` / `tool` / `reason` |

打开方式不变：`SPARK_AUDIT_LOG=1` 或 `SPARK_AUDIT_LOG=<path>`。记录里不写 prompt、参数正文或密钥；字符串统一走 `redact_secrets`。

### 3. 冷启动 p95

- `McpBridge` 每次启动的耗时写入 `SparkWebState.mcp_boot_samples`（最多 50 个样本），`/api/config` 返回 `mcp_boot`：`last_ms` / `p50_ms` / `p95_ms` / `samples`。
- MCP 设置页显示“启动耗时（本进程）：最近 / p50 / p95 / 采样数”。明确标注“本进程”，不把设置页重启耗时冒充跨进程冷启动。
- 新增 `scripts/mcp_cold_start.py`：每次采样都启动全新 Python 子进程、导入 Spark、启动真实 stdio MCP server，分别输出 wall（含解释器启动）与 bridge（只含 `McpBridge.start`）的 p50/p95。

本机（开发 VM，非腾讯云 2C2G）实测，5 次全新进程，`examples/mcp/echo_server.py`，1 个工具、0 错误：

```text
wall   p50/p95: 3049.0 / 3464.7 ms  (min 2881.7, max 3464.7)
bridge p50/p95: 1262.6 / 1353.9 ms  (min 1250.5, max 1353.9)
```

腾讯云 2C2G 的容器内数据需在部署环境重跑；本记录不把开发机数字当作线上指标。

## 测试

| 范围 | 结果 |
| --- | --- |
| Registry + 内置精选 + 指标单测 | **24 passed**（13.92s） |
| MCP 审计 + CLI MCP | **8 passed**（11.50s） |
| MCP / 设置后端回归（settings 60 项） | **60 passed**（36.18s） |
| 前端构建 + i18n gate | **539 keys aligned / 512 `t()` resolved**；主包 289.40KB（gzip 87.00KB），SettingsModal 59.37KB（gzip 14.42KB） |

## 边界

- 内置精选只验证了“数据结构、命令/白名单、离线首屏、CLI 添加”；没有在 CI 中真实启动 npx/uvx 的 11 个 server，首次下载与系统依赖仍由用户机器决定。
- 冷启动数字来自开发 VM 的 echo server，不代表腾讯云 2C2G、也不代表 Playwright/Serena 等重 server。
- 审计默认关闭，且只记录 MCP 边界动作；不替代 OTel trace。
- Registry 仍可能返回国内不可达条目，默认过滤逻辑不变。
