# 1.5.36 验收记录

主题：Agent Teams 账本只读视图。版本 `1.5.36`，基线 `1.5.35`（`22bbbd9`）。

## 范围

- 新增 `GET /api/teams` 与 `GET /api/teams?id=<team_id>`，只读投影 `.spark/teams/*.json`。
- 新增右侧工作台“团队”页，展示状态、goal、模式、成员摘要/错误/usage 与折叠的 `shared_context`。
- 不改变 `team` 工具运行时、并行/顺序协议、团队深度和预算约束。
- 不新增匿名入口；路由位于登录后的 API 分支。

## 安全与失败语义

- `team_id` 只接受 `^[0-9a-f]{12}$`；非法 400，合法但不存在 404，无法解析 500。
- 详情路径 `resolve()` 后必须直接位于 `.spark/teams`，符号链接越界拒绝。
- 列表跳过非规范文件名和损坏 JSON；按 mtime 倒序，最多 200 条。
- 列表只返回投影，不返回 `shared_context` 和完整成员摘要；详情才返回完整账本。
- usage 是成员 usage 的数值求和，`cost_usd=0` 仍不是 provider 真实账单。

## 验证

- `PYTHONPATH=src python -m pytest -q tests/test_teams.py tests/test_routes_sweep.py` → **79 passed**（46.43s）。
- `tests/test_routes_sweep.py::test_team_ledger_view_http` 覆盖列表、详情、部分成功、usage 合计、损坏账本跳过、路径穿越 400、缺失 404。
- 前端 `npm run check:i18n` → 1060 keys aligned、982 t() calls、无硬编码中文；`npx tsc -b` 通过；`npm run build` 通过，入口 `assets/index-B6HRKF6q.js`。
- 全量非 UI：`PYTHONPATH=src python -m pytest -q -k "not ui"` → **2137 passed、17 skipped、171 deselected、3 warnings，605.11s**。
- 生产部署：Ops 作业 `1796970677539` 成功，时间戳 `20261211-143116`，`bash scripts/deploy-ops.sh` 返回 `deployed: https://spark.badhope.top/`。
- 容器内管理员会话验证 `/api/status`：`version=1.5.36`、`model=Agents-A1`、`workdir=/workspace`。
- `/api/capabilities`：`tool=83, skill=9, mcp=0`，工具列表含 `task` 与 `team`。
- `/api/teams`：空列表返回 `200 {"teams":[]}`；`id=000000000000` 返回 `404 team not found`；`id=../x` 返回 `400 invalid team id`。
- 生产入口 `assets/index-B6HRKF6q.js`，资源可检出 `workbench.teams`、`团队账本` 与 `1.5.36`。

## 质量门禁备注

- `ruff` 改动 Python 文件通过，`git diff --check` 通过。
- `python scripts/check_file_sizes.py` 仍有既有失败；本切片新增 `src/spark/web/_handlers_teams.py` 约 110 行，`routes.py`、`i18n.ts`、`test_routes_sweep.py` 的小幅增长叠加在既有超基线之上，未改 baseline 掩盖。
- `mypy` 既有 `routing.py` / `tool_runner.py _turn_read_cache` 错误未在本轮处理。

## 已知边界

- 账本是运行结束后的审计记录，不是实时团队视图；运行中的团队不会出现在列表。
- 没有取消、重跑、删除账本或 Team Canvas。
- 不改变团队级独立预算、模型池和远程 worker。
- 真实 provider 账单对账仍暂停，不用 `cost_usd` 冒充真实账单。

## 下一步

进入 P1：3 个真实仓库任务的团队矩阵评测，记录 pass@1、人工介入、token 与失败恢复；不能用本轮 API/UI 测试或 Mock 矩阵冒充实测。
