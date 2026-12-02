---
description: 收尾当前任务：补证据、更新队列、提交
agent: refactor-runner
---

收尾当前任务：$ARGUMENTS

1. 跑任务卡“验收”里的全部命令，记录真实输出。
2. 把输出写进 `docs/refactor/tasks/<卡片>.md` 的“证据”区。
3. 更新 `docs/refactor/QUEUE.md`：状态、日期、证据摘要。
4. 检查 `git diff --stat`，确认只包含本任务相关文件。
5. 按 Conventional Commits 提交。
6. 输出收尾报告（任务/状态/改动/验证/提交/遗留）。

不要部署，不要重启服务。
