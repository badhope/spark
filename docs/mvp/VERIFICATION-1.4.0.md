# Spark 1.4.0 验收记录（MCP 工具网关第一切片）

日期：2026-12-03
分支：`mvp/1.0`
范围：设置 → 系统 → MCP 的配置面、健康状态与 Registry 一键加入；同时包含 1.3.1 的折叠栏与设置页排版收口。

## 已完成

- 设置「系统」组新增 MCP 页，列出 `mcp_servers`，支持新增、删除、改名。
- 传输方式支持 `stdio`、`sse`、`streamable_http`：
  - stdio：命令、参数；
  - 远程：URL、HTTP 请求头、超时。
- 每个 server 可配置只读工具与 `allowed_tools`；白名单空格分隔、支持 glob，留空保持“暴露全部工具”的兼容行为。
- `/api/config` 新增 `mcp_status`，逐 server 返回 `connected` 与 `tools`；设置页显示「已连接 · N 个工具」/「未连接」，并保留 `mcp_errors` 原文与「刷新状态」。
- 恢复 MCP Registry 浏览：`/api/mcp/registry/search` 的官方 registry + Glama + 国内可用性标签；网络不可达时使用离线样本；stdio / remote 条目均可一键预填当前表单。
- 保存时提交 `mcp_servers`，沿用既有 `_apply_mcp_servers` 重建 `McpBridge`；`env_replace`、命令/URL 未变时恢复敏感 env/header 原值。
- 1.3.1 UI 收口：浏览器工具栏与右栏可折叠；手机端 Field 标签/hint 上下排列；演示条收窄、测试结果上移、环境变量与推理强度收进「高级设置」。

## 测试

| 范围 | 结果 |
| --- | --- |
| MCP / 设置后端回归（`test_mcp_settings_restore.py`、`test_settings_api.py`、`test_settings_backend_fixes.py`） | **60 passed**（36.71s） |
| 产品定位（`test_product_positioning.py`） | **5 passed**（10.89s） |
| 设置页全 tab 渲染与控制点击 | **3 passed**（44.93s） |
| MCP 设置 UI（新增行、Registry 弹窗、Esc 只关一层） | **1 passed**（15.14s） |
| MCP 专项单测（bridge / boundary / CLI / expose / registry / resources） | **59 passed**（12.86s） |
| MCP 安全、stdio 与 streamable 集成 | **48 passed**（45.24s） |
| 前端构建 + i18n gate | **537 keys aligned / 510 `t()` resolved**；无硬编码中文 UI |

## 手工验收

临时服务使用真实 `McpBridge` 与仓库内的最小 FastMCP stdio server（`examples/mcp/echo_server.py`）：

```text
/api/config -> mcp_status=[{"name":"demo","connected":true,"tools":1}]
mcp_errors -> []
```

- 桌面 1440×900：`?panel=settings&tab=mcp` 直接进入 MCP 页，显示「1 个已配置」「已连接 · 1 个工具」；命令与参数完整可见；「添加服务器」「从 Registry 浏览」入口可用。
- 手机 390×844：同一页可滚动，标签、传输方式、命令、参数不溢出；底部保存条保持可见。
- Registry 弹窗实测可返回官方 registry 结果；网络不可达时由后端返回 `source=offline`，前端显示离线提示。

截图：

- `docs/mvp/screenshots/desktop-mcp-1.4.0.png`
- `docs/mvp/screenshots/mobile-mcp-1.4.0.png`
- `docs/mvp/screenshots/mobile-mcp-error-1.4.0.png`（命令 `/bin/false` 的失败态：1 个启动失败、未连接、错误原文）

## 边界

- 这是 MCP 工具网关 v1 的第一切片：配置、发现与健康状态先行；内置精选入口未接回（旧版 8 个预设尚未迁入），审计事件与冷启动 p95 指标未给出数据。
- 工具调用仍走既有 `mcp__server__tool` 注册与 policy，不绕过审批；`allowed_tools` 为空时保持历史兼容行为。
- Registry 一键加入只预填表单；stdio server 需要本机有对应命令（npx / uvx / 可执行文件），远程 server 仍受网络与鉴权影响。
- 未做公共插件市场、OAuth 托管、server 版本治理或禁用开关（删除配置即移除）。
