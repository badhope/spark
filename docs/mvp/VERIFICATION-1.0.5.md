# Spark 1.0.5 MVP 验收记录（2026-12-03）

## 结论

1.0.5 是当前可运行的本地 Agent MVP：对话、Agent 工具调用、写文件审批、实际落盘、工作台变更、会话恢复、手机/桌面布局全部走通。真实 Provider 未接 Key，不作为本轮验收项。

## 自动化

```bash
cd web && npm run build
# 383 modules transformed; SettingsModal 48.63KB / gzip 11.66KB
# 主包 index-B7rgEe1j.js 347.11KB / gzip 107.78KB
# 无 Terminal/ExecutionGraph/Replay chunk

.venv/bin/python -m pytest \
  tests/test_version_consistency.py \
  tests/test_product_positioning.py \
  tests/test_frontend_invariants.py \
  tests/test_mock_demo.py -q
# 22 passed
```

## 浏览器 E2E（Mock）

1. 桌面 1440×900 新建会话，输入 `create file report.md`。
2. Agent 发起 `write_file`，审批卡出现：中风险、影响范围“写入文件”、路径 `mock-note.txt`、3 行 diff。
3. 点击“允许本次”，工具 0.0s 完成，回复 `Done. Tool results applied.`。
4. 仓库根实际出现 `mock-note.txt`，内容为 `# Spark MVP` + `Mock write tool approved and written.`。
5. 工作台“变更”同时列出 `?? mock-note.txt` 与源码 diff。

截图：`docs/mvp/screenshots/desktop-approval-1.0.5.png`、`docs/mvp/screenshots/desktop-write-result-1.0.5.png`。

## 手机

390×844 视口验证首屏、输入区、会话恢复；审批卡单独验证：底部弹出，显示中风险、路径、3 行 diff，点击“允许本次”后 `write_file` 0.0s 完成。截图 `docs/mvp/screenshots/mobile-approval-1.0.5.png`。

## 仍然不是

- 不是线上部署；服务器保持下线。
- 不是真实模型回答；所有回答都标注 Mock。
- 不是完整高级能力；记忆、MCP、Skills、Prompts、插件、知识库、Wiki、自动化、队列、回放、多模型档案已从 MVP 界面移除，按 minor 逐步加回。
