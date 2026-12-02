---
name: Spark 任务工作流
description: 领取并执行 docs/refactor 里的一张波次任务卡。用于“开始做 W0/W1/…”、拆文件、立骨架、迁移、Go/Rust 改造等任何重构任务。
---

# Spark 任务工作流

## 何时用

用户说“开始 W<N>”“继续重构”“按任务卡做”时，用本技能。一次只执行一张卡。

## 执行顺序（严格按序，不得跳步）

1. 读 `docs/refactor/README.md` 的“怎么领一个任务”。
2. 读 `docs/refactor/QUEUE.md`，确认目标波次是 `未开始` 或 `进行中`。
3. 读 `docs/refactor/00-总纲.md` 中与本次相关的章节，不读无关章节。
4. 读 `docs/refactor/tasks/<目标卡>.md`，逐条抄下“步骤”和“验收”。
5. 检查前置条件（卡里写的命令），任一不满足就先报告，不要开始。
6. 建分支：`git switch -c w<N>/<topic>`。
7. 按卡里的步骤执行；每完成一个步骤就跑一次相关测试。
8. 收尾：跑验收命令 → 把**真实输出**贴进卡片“证据”区 → 更新 `QUEUE.md` 状态与日期。
9. 提交（Conventional Commits），报告改了什么、验证了什么、还剩什么。

## 硬规则

- 不跨卡并行；不顺手做卡外的事，发现的问题记到 `QUEUE.md` 的“途中发现”。
- 不改 `/root/spark-src`，不运行 `spark-deploy`，不重启 `spark-web`。
- 不删测试、不 skip、不放宽 `.importlinter` 既有契约。
- 任何“为了让它跑通”的临时改动，必须在提交前删掉或写进 `QUEUE.md`。

## 结束条件

- 卡里“验收”全部有输出为证，且 `QUEUE.md` 已更新。
- 若验收失败：不要假称完成，把失败输出贴进证据区，状态改回 `进行中`，并说明下一步。

## 参考

- `docs/refactor/01-执行手册.md`：命令与环境
- `docs/refactor/02-模块化.md`：目录与依赖规则
- `docs/refactor/03-治理.md`：门禁与提交规范
