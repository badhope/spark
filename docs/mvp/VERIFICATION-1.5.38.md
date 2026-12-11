# 1.5.38 验收记录

主题：Agent Teams 真实评测试点（3 个独立夹具 × Agents-A1 × sequential）。版本 `1.5.38`，基线 `1.5.37`（`529f656`）。

## 范围

- 新增 `scripts/run_team_eval.py`、`scripts/run_team_matrix.py`、`scripts/build_team_scorecard.py`。
- 新增内置分数卡 `team-pilot-agents-a1-20261211`：3/3 passed，真实 team 调用，2 名成员均 ok。
- 原始报告与 NDJSON 保存在 `docs/mvp/artifacts/team-eval/`；证据中心通过 `/api/evals` 自动显示。
- 不修改团队运行时；本切片只补评测入口和证据。

## 真实结果

| 任务 | 耗时 | 工具 | 改动文件 | 输入/输出 token | 结果 |
|---|---:|---:|---:|---:|---|
| shop-refactor | 218.3s | 18 | 6 | 67,857 / 814 | passed |
| ledger-normalize | 376.2s | 35 | 5 | 66,641 / 1,618 | passed |
| textcase-refactor | 130.8s | 21 | 7 | 58,211 / 918 | passed |

- pass@1 = 3/3；三次 `team_called=true`、2 名成员均 `ok=true`、独立 pytest 均 exit 0。
- shop 首次运行 700.4s、49 工具、176,088/1,800 token，最终 18 passed，但 runner 把所有 tests/ 改动判失败；修正 `--allow-test-changes` 后复跑为正式样本，原始误判报告保留。
- parallel 模式运行器已支持，但没有跑；这不是完整矩阵。

## 验证

- `tests/test_team_eval.py`：事件解析、team prompt、矩阵聚合，3 passed。
- `tests/test_routes_sweep.py::test_eval_scorecard_view_http`：现在校验内置 long-task 与 team-pilot 两张卡；通过。
- 前端 `check:i18n`、`tsc -b`、`vite build` 通过（版本 1.5.38，入口 `assets/index-al0xrHLh.js`）。
- 全量非 UI：**2140 passed、17 skipped、172 deselected、3 warnings，697.38s**。
- 生产部署：**已完成**。Ops 作业 `1796978365385`，时间戳 `20261211-163924`；`/api/status` 返回 `version=1.5.38`、`model=Agents-A1`；前端入口 `assets/index-al0xrHLh.js`；`/api/evals` 返回 long-task 与 team-pilot 两张卡，团队卡详情 3/3、3 个 task 的 team_id/工具数/token 与报告一致。

## 质量门禁备注

- `ruff` 新增 Python 脚本通过。
- `check_file_sizes.py` 既有失败未处理；新增脚本均低于 600 行。
- 临时模型配置只在本机 `/tmp`，未提交；报告里的 `model_config` 是临时路径，不包含密钥。

## 已知边界

- 单模型、单模式、3 个受控夹具，不是第三方仓库或多模型矩阵。
- `cost_usd=0.0` 是估算，不是真实账单。
- 团队深度仍为 1；无 parallel 切片证据；无发布门禁。
