---
description: 把口语需求转成结构化需求卡
agent: spec-writer
---

把下面的需求转成需求卡：$ARGUMENTS

要求：

1. 按 spec-writer 的固定结构输出（背景/目标/范围/约束/验收/输出格式/停止条件）。
2. 用户没说的，选一个最合理假设并标注“假设：…”。
3. 一条需求含多个目标就拆成多张卡。
4. 把结果写入 `docs/refactor/inbox/$(date +%F)-<slug>.md`（slug 用英文短横线），不要改其他文件。
