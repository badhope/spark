# 1.5.42 验收记录

主题：Team Canvas v1（只读执行图）。版本 `1.5.42`，基线 `1.5.41`（`6bcf86c`）。

## 1. 本轮改动

| 层 | 改动 | 代码 |
| --- | --- | --- |
| 团队运行时 | 并行/顺序成员都捕获子工具 `tool_end`，按成员记录工具名 + 成功/失败，单成员最多 50 条 | `src/spark/core/team_runner.py` |
| 账本 | `.spark/teams/<id>.json` 的每个成员新增 `tools`；原子写入与 id 校验保持不变 | `src/spark/teams.py` |
| API | `/api/teams` 汇总 `tool_count` / `failed_tool_count`；详情继续返回原始成员/工具/错误 | `src/spark/web/_handlers_teams.py` |
| Web | 团队面板新增 `Lead → 成员 → 工具` 只读执行图；失败成员/工具标红，成员摘要、用量、原始错误保留在下方 | `TeamsPanel.tsx`、`teamApi.ts`、`i18nWorkbench.ts` |

## 2. 定向测试

- `tests/test_teams.py` → **15 passed**：新增成员级工具轨迹采集、失败工具、50 条上限和账本 `tools` 保存断言。
- `tests/test_routes_sweep.py::test_team_ledger_view_http` → passed：API 列表返回 `tool_count=2`、`failed_tool_count=1`，详情保留失败工具。
- 本地真实浏览器渲染（临时工作区，mock provider）：执行图、Lead、backend/tester、write_file/run_tests、失败错误均可见；截图见 `docs/mvp/screenshots/teams-graph-1.5.42.png`。
- 前端 `npm run build`：i18n **1134 keys / 1066 `t()`**；入口 `assets/index-CgJE1kGY.js`（447.16 kB，gzip 129.65 kB）。

## 3. 全量

- `PYTHONPATH=src python -m pytest -q` → **2334 passed, 17 skipped, 3 warnings，978.17s**。
- `ruff check` 对改动 Python 文件通过；`git diff --check` 通过。

## 4. 生产

- 部署：待执行。
- `/api/status`、`/api/teams` 与团队面板截图：待验证。

## 5. 边界

- 本版只做**只读执行图**，没有节点重跑、禁用、节点级预算停机或人工接管；这些继续留在 `docs/roadmap/HARD-TODO/06-team-canvas.md`，不按完整 Team Canvas 计。
- 旧账本没有 `tools` 字段时显示“无工具记录”，不伪造历史工具轨迹。
