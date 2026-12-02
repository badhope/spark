# Spark 1.0.0 MVP 验收记录（2026-12-03）

## 验收范围

1.0.0 只验收 P0：本地可运行、对话、改代码工具链、审批、会话恢复，以及手机/桌面两套布局。高级能力不作为 1.0.0 的完成条件。

## 自动化证据

```bash
cd web && npm run build
# i18n gate passed: 1144 keys aligned, 916 t() calls resolved
# 564 modules transformed, build passed

.venv/bin/python -m pytest \
  tests/test_version_consistency.py \
  tests/test_product_positioning.py \
  tests/test_web_sse.py::test_web_approver_cancel_interrupts_wait \
  tests/test_checkpoints.py -q
# 12 passed

.venv/bin/python -c "import spark; print(spark.__version__)"
# 1.0.0
```

## 浏览器验收

服务：`.venv/bin/python -m spark web --provider mock --model mock --port 8123 --workdir <repo>`

| 检查项 | 结果 | 截图 |
|---|---|---|
| 手机 390×844 首屏、会话恢复、输入框与底部栏 | 通过 | `docs/mvp/screenshots/mobile-chat.png` |
| 桌面 1440×900 会话侧栏、对话主区、顶部工具、工作台 | 通过 | `docs/mvp/screenshots/desktop-chat.png` |
| 设置只有模型/外观/系统三组六页；Agent 只保留审批、沙箱、轮数、预设、超时、输出、护栏 | 通过 | `docs/mvp/screenshots/desktop-settings.png` |
| 新建会话输入 `list files`，Agent 发起 `list_dir .` 工具调用，完成后返回 `Done. Tool results applied.`，耗时约 4 秒 | 通过 | `docs/mvp/screenshots/desktop-tool-call.png` |
| 刷新后会话与工具调用记录仍在 | 通过 | — |

## 1.0.0 明确未验

- 真实 Provider（非 Mock）的在线连接与大模型工具选择，未接真实 Key。
- 浏览器内的人工审批弹层与写文件端到端；当前以 `test_web_sse` 审批等待与 `test_checkpoints` 回归作为后端证据，历史版本的审批弹层截图不作为 1.0.0 证据。
- 手机端真机触控；只验证了 390×844 视口。
- 服务器部署；本轮不部署。

## 已知残留（下个小版本清理）

- `SettingsModal` 仍保留 memory/skills/prompts/plugins/knowledge/wiki/automations/mcp/remote/queue/debug 的组件文件和 JSX 分支，只是没有入口。
- `RightPanel` 仍保留 run/web/trace/tasks 分支与 Terminal/ExecutionGraph 懒加载，构建产物仍输出对应 chunk。
- `App` 仍挂载 Checkpoint/Replay/RemoteUnlock 等高级面；Checkpoint 是 MVP 安全能力，Replay/Remote 待定。
