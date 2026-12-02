---
description: 查看改造进度与工作区状态，只读
agent: plan
---

只读汇报，不要改任何文件。

1. 读 `docs/refactor/QUEUE.md`，输出波次状态表。
2. 跑 `git status --porcelain` 与 `git log --oneline -5`，说明当前分支与未提交改动。
3. 对比任务卡的验收项，指出“已完成但未验收”和“进行中卡住”的项。
4. 给下一步建议，只列一条最该做的。

输出不超过 20 行。
