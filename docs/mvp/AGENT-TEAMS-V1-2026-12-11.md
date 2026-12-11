# Agent Teams v1（2026-12-11）

## 为什么先做这个

`docs/mvp/AGENT-HARNESS-GAP-2026-12-11.md` 把「Agent Teams 多 Agent 协作协议」列为 P0。此前的 `task` 已经能并行 4 个子代理，但它是**无状态扇出**：成员之间没有共同目标、没有角色简报、没有团队账本，也没有办法表达“B 依赖 A 的产物”。把 4 个 task 改个名字不算团队，所以 v1 先补协议，不先做 Team Canvas。

## 用户可见行为

主 Agent 是团队 lead，调用新的 `team` 工具：

```json
{
  "goal": "让 checkout 的金额计算和回归测试同时通过",
  "mode": "sequential",
  "shared_context": "只改 src/shop 和 tests/shop；最终必须 pytest 通过。",
  "members": [
    {"agent": "backend", "brief": "修正 cart total 计算，并运行相关单测。"},
    {"agent": "tester", "brief": "基于 backend 的改动补回归测试，运行完整 pytest。"}
  ]
}
```

约束：

- 成员必须是 `<available_subagents>` 里真实存在的声明式代理（`.claude/agents/*.md`），未知或损坏的 agent 文件直接报错；不会把匿名 worker 伪装成专家。
- 2–4 名成员，沿用现有并发上限；成员不能再派生 team（子回路没有 `task_runner`），团队深度固定为 1。
- `parallel`（默认）：成员各自独立，brief 必须是不重叠的文件/模块；成员之间**不能实时通信**。
- `sequential`：完成一个成员后，把它的摘要写进下一个成员的 prompt（`<completed_by_teammates>`），用于表达依赖。这是 v1 唯一支持的跨成员交接方式。
- 主 Agent 只收到每名成员的最终摘要；成员自己的工具、计划和审批事件仍通过 `subtask_*` 实时转发。

## 事件与账本

新增事件：

- `team_start`：`team_id`、`goal`、`mode`、成员 `{index, agent, brief}`。
- `team_end`：`team_id`、`mode`、成员 `{index, agent, ok}`、`ledger`、`errors`。
- 既有 `subtask_start` / `subtask_end` / `subtask_progress` / `subtask_trace` 携带 `team_id`（有团队时）；子代理工具事件继续带 `subtask_index`，执行图可以画 root → team → member → tool。

账本写在 `<workdir>/.spark/teams/<team_id>.json`，由父进程原子写入，目录权限 `0700`。`.spark` 是受保护路径，子代理工具默认读不到，因此账本是**审计记录**，不是实时共享黑板。内容：

```json
{
  "version": 1,
  "team_id": "12hexchars",
  "goal": "...",
  "mode": "parallel",
  "shared_context": "...",
  "started_at": "2026-12-11T...",
  "finished_at": "2026-12-11T...",
  "members": [
    {"index": 0, "agent": "backend", "brief": "...", "ok": true, "summary": "...", "error": "", "usage": {"input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0}}
  ],
  "errors": []
}
```

## 失败语义

- 参数错误（少于 2 人、多于 4 人、缺少 brief、未知 agent、`shared_context` 超过 12k 字符）：直接返回 `ok=false`，不启动任何成员。
- 某个成员失败或空输出：团队仍返回所有已完成成员的摘要，但整体 `ok=false`，`error` 列出失败成员；主 Agent 可以只重跑失败成员或改派。
- 账本写入失败：成员产物仍然返回，但 `ok=false` 且带 `ledger_error`，不把“没有审计记录”伪装成成功。
- 单个成员摘要上限 20k 字符，避免一个成员吃掉 lead 的上下文；账本中保留截断标记。`goal` / `brief` 各上限 4k，`shared_context` 上限 12k。
- 每个成员的 `turn_end` usage 会记入账本和工具结果的 `members[].usage`，团队合计写入 `usage`；它只是成本可见，不在 v1 做强预算拦截。

## 与 `task` 的分工

| | `task` | `team` |
|---|---|---|
| 目标 | 一次性的并行研究/探索 | 一个共同目标下的多角色交付 |
| 成员关系 | 无 | 共享 goal / shared_context；sequential 可交接 |
| 角色 | 可匿名 | 必须是声明式 agent |
| 审计 | 只有摘要 | 摘要 + `team_id` + 账本 |
| 适用 | “分别看看这三个模块” | “后端修、测试补、最后一起过门禁” |

## 已验证

- `tests/test_teams.py`：14 项，覆盖参数校验、未知 agent、prompt 注入、账本路径穿越、并行真实工具路径、sequential 摘要交接、schema/policy 暴露。
- 定向回归：`test_teams.py + test_p1_04_declsubagent.py + test_polish_round2.py + test_p1_capabilities.py` 共 83 passed。
- 前端：`check:i18n` 1039 keys、`tsc -b`、`vite build` 通过；`team` 与 `task` 共用子代理卡，团队结果按成员展示。
- 全量非 UI 与生产验证见 `VERIFICATION-1.5.35.md`；账本视图见 `AGENT-TEAMS-LEDGER-2026-12-11.md`。

## 已知边界（不在 v1）

- 没有实时共享黑板/成员间消息；parallel 成员不能互相读取产物。
- 没有 `team` 清单文件或团队模板市场；成员在调用参数里内联。
- 没有团队级独立预算/模型池；成员继承父配置，声明式 agent 可各自覆盖 model。
- 没有 Team Canvas 可视化编排；先保证协议和账本可审计。
- 账本 HTTP 列表/详情已在 1.5.36 补齐：`GET /api/teams[?id=]` + 工作台“团队”页；仍不支持实时团队查看、取消或重跑。

## 真实模型冒烟

- 模型/模式：`qwen3.8-max`，`sequential`，成员 `writer` + `checker`。
- 任务：writer 创建 `team_note.txt`（内容 `hello from writer`），checker 独立读取并逐字节校验。
- 结果：`team` 工具 `ok=true`，两名成员均 `ok=true`；checker 通过 `read_file`、`wc -c`、`od -c`、`ls -l` 确认 17 字节且内容精确匹配；主 Agent 没有自己创建文件。
- 回执：`usage.input_tokens=19891`、`output_tokens=478`、`reasoning_tokens=28`；`cost_usd=0.0` 且 `source=estimated`，只作为估算，不当真实账单。
- 耗时：父回合 56.5s，父级 2 rounds / 1 tool call（团队成员的工具调用另计）。
- 证据：`docs/mvp/artifacts/team-smoke/{ledger.json,summary.json}`，账本 `team_id=00c153f96052`。

这是一次协议与真实模型链路的冒烟，不是 3 个真实仓库任务的完整评测；后者仍属于下一轮评测闭环。
