---
description: 领取下一个未开始的任务卡并执行
agent: refactor-runner
---

读 `docs/refactor/QUEUE.md`，找第一个状态为“未开始”的波次；如果用户指定了 $ARGUMENTS，则按指定波次执行。

按 `docs/refactor/README.md` 的“怎么领一个任务”走：

1. 读任务卡，列出步骤与验收。
2. 跑前置检查。
3. 建分支并执行。
4. 每步验证，收尾跑全量。
5. 把真实输出写进卡片证据区，更新 QUEUE。
6. 提交，输出标准收尾报告。

不要问“是否继续”，直接把这张卡做完。
