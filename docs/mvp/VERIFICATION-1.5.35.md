# 1.5.35 验收记录

主题：Agent Teams v1。版本 `1.5.35`，基线 `1.5.34`（`9b19107`）。

## 交付

- 新工具 `team`：2–4 名声明式专家围绕一个 goal 协作；`parallel` 默认、`sequential` 把前一名成员的摘要交给下一名。
- 新模块 `src/spark/teams.py`：参数校验、成员 prompt、团队账本原子写入。
- 运行时 `src/spark/core/team_runner.py`：`_run_team_tool`，并行复用既有 `spawn_subtasks_parallel`，顺序模式逐成员执行。
- 事件：`team_start` / `team_end`；`subtask_*` 事件带 `team_id`；前端 `team` 与 `task` 共用子代理卡，团队结果按成员展示。
- 账本：`<workdir>/.spark/teams/<team_id>.json`，父进程写入，目录 `0700`，`team_id` 只接受 12 位小写十六进制，防路径穿越。

## 测试

- `tests/test_teams.py`：14 passed。覆盖参数校验（人数/未知 agent/mode/shared_context 上限）、prompt 注入（parallel 无队友摘要、sequential 有）、账本写入与路径穿越、真实 `team` 工具并行/顺序路径、schema 与 policy 暴露。
- 定向回归：`test_teams.py + test_p1_04_declsubagent.py + test_polish_round2.py + test_p1_capabilities.py` 共 83 passed。
- 真实模型冒烟：`qwen3.8-max` / `sequential` / `writer` + `checker`，`team` 工具 `ok=true`，两名成员均 `ok=true`；checker 独立确认 `team_note.txt` 为 17 字节的 `hello from writer`。父回合 56.5s、2 rounds、1 次 team 调用；团队 usage 合计 `input_tokens=19891`、`output_tokens=478`、`reasoning_tokens=28`，`cost_usd=0.0` 仅为估算。证据：`docs/mvp/artifacts/team-smoke/`（`ledger.json`、`summary.json`，`team_id=00c153f96052`）。
- 前端：`npm run check:i18n` 1039 keys aligned、`npx tsc -b`、`npm run build` 通过。
- ruff：改动文件全部通过。

## 全量非 UI

- 命令：`PYTHONPATH=src python -m pytest -q -k "not ui"`。
- 结果：**2136 passed、17 skipped、171 deselected、3 warnings，692.25s（0:11:32）**。

## 生产

- 部署作业 `1796961093829` 成功，时间戳 `20261211-115132`；`bash scripts/deploy-ops.sh` 返回 `deployed: https://spark.badhope.top/`。
- 登录后 `GET /api/status` 返回 `version=1.5.35`、`model=Agents-A1`、`workdir=/workspace`。
- `GET /api/capabilities` 返回 `tool=83, skill=9, mcp=0`，工具列表同时包含 `task` 与 `team`（部署前为 82 / 仅 `task`）。
- 生产入口 `assets/index-B1i2uhZU.js`；资源中可检出 `teamMembers`、`团队 ·`、`subtask.failed`，说明前端团队卡文案已上线。

## 已知边界

- 团队账本当前只落盘，没有 HTTP 列表/详情接口。
- 没有实时共享黑板；parallel 成员不能互相读取产物，依赖请用 `sequential`。
- 没有 Team Canvas / 团队模板市场 / 团队级独立预算。
- 成员不能再派生 team，团队深度固定为 1。
