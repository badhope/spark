# Agent Teams 账本视图（1.5.36，2026-12-11）

## 为什么补这一块

Agent Teams v1 已经有 `team` 工具、团队事件和 `.spark/teams/<team_id>.json` 账本，但账本只能靠工具回执里的路径或登录机器读文件。对“可审计的多 Agent”来说，这还差最后一段：团队跑完之后，用户要能在 Web 工作台里直接回答“谁参与了、谁失败、花了多少、交接了什么”，而不是把 JSON 当附件传来传去。

1.5.36 只补只读查看，不改变团队运行时，也不做 Team Canvas。

## API

### `GET /api/teams`

列出 `<workdir>/.spark/teams/*.json` 的投影，最近修改的在前，最多 200 条。

```json
{
  "teams": [
    {
      "team_id": "00c153f96052",
      "goal": "Create and verify team_note.txt",
      "mode": "sequential",
      "started_at": "2026-12-11T03:41:00+00:00",
      "finished_at": "2026-12-11T03:42:00+00:00",
      "member_count": 2,
      "ok_count": 2,
      "status": "ok",
      "error_count": 0,
      "usage": {"input_tokens": 19891, "output_tokens": 478, "cost_usd": 0.0}
    }
  ]
}
```

- `status` 由成员 `ok` 推导：全部成功 `ok`、部分成功 `partial`、全部失败 `failed`、没有成员 `unknown`。
- `usage` 是各成员 `usage` 的数值字段求和；`cost_usd=0` 仍只代表账本里的估算值，不是 provider 真实账单。
- 文件名不是 12 位小写十六进制的 JSON 直接跳过；损坏 JSON 也跳过，不让一条坏账本把列表打成 500。

### `GET /api/teams?id=<team_id>`

返回 `{"team": <完整账本>, "summary": <列表投影>}`。`team` 含 `goal`、`mode`、`shared_context`、`members[]`（brief/summary/error/usage）和团队 `errors`；`summary` 提供统一的状态和合计。

- `id` 不是 12 位小写十六进制：`400 invalid team id`。
- 合法但不存在：`404 team not found`。
- 账本无法解析：`500 cannot read team ledger`。
- 路径解析后必须仍直接位于 `.spark/teams`，符号链接越界同样拒绝。

## 权限与边界

- 路由挂在需要登录的 Web API 分支，和 `/api/autopilot` 一样，不新增匿名入口。
- 只读：没有删除、取消、重跑、编辑团队账本的接口。
- 账本是**运行结束后的审计记录**，不是实时共享黑板；运行中的团队不会出现在这里，成员也不能通过它通信。
- 不改变团队级预算、模型池、并行上限或深度 1 的约束。
- Team Canvas、团队模板市场、远程 worker 仍是后续模块。

## Web 工作台

- 右侧工作台新增“团队”页，和“自动”页同宽。
- 列表显示状态、goal、模式、成员数、成功数、team_id；10 秒刷新一次。
- 详情显示完整 goal、开始/结束时间、团队用量、每名成员的 brief/摘要/错误/个人用量；`shared_context` 默认折叠，避免长上下文撑爆面板。
- 状态颜色：全部成功绿、部分成功黄、全部失败红、无成员中性。

## 验证

- `tests/test_routes_sweep.py::test_team_ledger_view_http`：列表、详情、部分成功、usage 合计、损坏账本跳过、路径穿越 400、缺失 404。
- `tests/test_teams.py` 14 项继续通过。
- 前端 `npm run check:i18n`（1060 keys）、`tsc -b`、`vite build` 通过。
- 全量非 UI 与生产验证见 `docs/mvp/VERIFICATION-1.5.36.md`。

## 下一步

Teams 的“可查看”已经补齐，但“是否真的变强”还没有证据。下一块应进入 P1：用 3 个真实仓库任务（前后端拆分、测试补齐、跨模块重构）跑团队矩阵，记录 pass@1、人工介入、token 和失败恢复；不能用这次账本测试或 Mock 矩阵冒充模型能力评测。
