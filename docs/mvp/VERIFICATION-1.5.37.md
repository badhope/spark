# 1.5.37 验收记录

主题：真实评测分数卡与轨迹回放。版本 `1.5.37`，基线 `1.5.36`（`6099018`）。

## 范围

- 新增 `GET /api/evals` / `GET /api/evals?id=<scorecard_id>`，读取内置与 `.spark/evals` 分数卡。
- 内置 `longtask-agents-a1-20261211` 由 3 个真实长任务报告和 `shop-refactor-kill9` 恢复报告聚合，pass@1 = 3/3。
- 右侧工作台新增“证据”页：评测卡列表/详情 + 当前会话 turn 级轨迹回放。
- 新增 `scripts/build_eval_scorecard.py`，可从 `run_autopilot_bench.py` 报告重建分数卡。
- 不重新执行工具、不修改工作区、不把 MockProvider 结果写进分数卡。

## 安全与数据来源

- 分数卡 id 只接受 `^[a-z0-9][a-z0-9-]{0,63}$`；非法 400，缺失 404。
- 只读扫描内置包目录与 `<workdir>/.spark/evals/*.json`；坏 JSON、非法 id 跳过，不把列表打成 500。
- 内置分数卡数据来自 `docs/mvp/artifacts/longtask/{shop-refactor,ledger-normalize,textcase-refactor,shop-refactor-kill9}/report.json`。
- 轨迹数据来自 `$SPARK_HOME/replays/<session_id>.jsonl`，沿用既有 `/api/replays` 与 `/api/replays/turn`，不新增写入路径。

## 验证

- `tests/test_routes_sweep.py::test_eval_scorecard_view_http`：列表、详情、pass@1、恢复证据、坏分数卡跳过、非法/缺失 id。
- `tests/test_replay.py` 与团队账本路由回归继续通过。
- 前端 `npm run check:i18n` → 1093 keys aligned、1019 t() calls、无硬编码中文；`npx tsc -b` 通过；`npm run build` 通过，入口 `assets/index-D1xTPbAO.js`。
- 全量非 UI：`PYTHONPATH=src python -m pytest -q -k "not ui"` → **2138 passed、17 skipped、171 deselected、3 warnings，715.90s**。
- 生产部署：Ops 作业 `1796975540487` 成功，时间戳 `20261211-155218`，`deploy-ops.sh` 返回 `deployed: https://spark.badhope.top/`。
- 容器内管理员会话验证 `/api/status`：`version=1.5.37`、`model=Agents-A1`、`workdir=/workspace`；`/api/capabilities` 为 `tool=83, skill=9, mcp=0`。
- `/api/evals`：1 张分数卡 `longtask-agents-a1-20261211`；详情 `pass@1=1.0`、3 个任务、恢复证据存在；非法/缺失 id 返回 400/404。
- `/api/replays` 返回真实会话 turn；生产入口 `assets/index-D1xTPbAO.js`，资源可检出 `workbench.evidence`、`证据中心` 与 `1.5.37`。

## 质量门禁备注

- `ruff` 改动 Python 文件通过；`git diff --check` 待复查。
- `python scripts/check_file_sizes.py` 仍有既有失败；新增 `_handlers_evals.py` 107 行、`EvidencePanel.tsx` 约 395 行，未改 baseline 掩盖。
- `mypy` 既有错误不在本轮处理。

## 已知边界

- 这是“已完成的真实单 Agent 长任务”分数卡，不是本轮重新跑，也不是团队矩阵。
- 3 个夹具是独立受控仓库，不是第三方开源仓库。
- 成本金额为空，不能拿 0 美元冒充真实账单。
- 评测尚未接入强制发布门禁；轨迹回放是只读，不重放工具副作用。
