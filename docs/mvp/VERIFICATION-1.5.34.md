# 1.5.34 验收记录

日期：2026-12-11。

## 交付

1. **Autopilot 运行视图**：`GET /api/autopilot[?id=]` 只读投影 `.spark/autopilot/*.json`；右侧工作台新增“自动”页，展示阶段、轮次、测试门、成本、进程在线和最近轮次。运行 ID 只接受目录内文件名，拒绝路径穿越。
2. **基准成本回执**：`scripts/run_autopilot_bench.py` 报告新增 `tokens.cost_usd`、`tokens.priced_calls`、`cost_usd`、`cost_source`、`budget_ok` / `budget_status`；未收录模型明确为 `unpriced`，不再把 `0.0` 当成真实成本。
3. **基准门禁选项**：新增 `--allow-test-changes`，任务显式要求补回归测试时不再因为 `tests/` 变更误判失败。
4. **多模型矩阵**：同一 `shop5` 夹具上跑 `qwen3.8-max`、`deepseek-v4-pro`、`minimax-m4`；详见 `docs/mvp/AUTOPILOT-RUN-VIEW-2026-12-11.md`。

## 定向验证

- `PYTHONPATH=src python -m pytest -q tests/test_routes_sweep.py tests/test_autopilot.py tests/test_cli_autopilot.py`：94 passed。
- `tests/test_autopilot_bench.py`：2 passed（有价/无价 token 汇总、缺失数据库）。
- `tests/test_routes_sweep.py::test_autopilot_run_view_http`：列表、详情、路径穿越 400、缺失 404。
- `tests/test_routes_sweep.py::test_autopilot_pid_probe_does_not_signal_self`：当前进程存活、0 与非法 PID 不存活；Windows 分支用 `OpenProcess`/`GetExitCodeProcess`，不对进程发信号。
- `python3 -m ruff check` 改动 Python 文件：通过。
- 前端 `npm run build`：`check:i18n` 1037 keys、`tsc -b`、`vite build` 通过。

## 非 UI 全量

命令：`PYTHONPATH=src python -m pytest -q -k "not ui"`。

**2124 passed、17 skipped、168 deselected、3 warnings，699.26s**。

## 模型矩阵

| 模型 | 结果 | 轮次 | 工具调用 | 文件 | 耗时 | 独立测试 |
|---|---|---:|---:|---:|---:|---|
| `qwen3.8-max` | passed，`threshold_ok=true` | 2 | 31 | 6 | 300.5s | 29 passed |
| `deepseek-v4-pro` | passed，旧门禁 `threshold_ok=false` | 2 | 49 | 6 | 498.5s | 29 passed |
| `minimax-m4` | 代码通过、runner 判 failed | 2 | 24 | 6 | 645.7s | 33 passed |

`deepseek-v4-pro` 的报告生成于 `--allow-test-changes` 之前，新增测试文件被旧门禁判为“测试被改”；代码测试实际通过。`minimax-m4` 两轮都超过 300 秒，状态 `failed`，但最终 pytest exit 0，报告保留这一矛盾，不改成通过。

## 未完成

- 真实 provider 扣费账单仍未对账；`cost_usd` 只是 models.dev 估算，未收录模型为 `unpriced`。
- 运行视图只读，停止/恢复仍走队列，不支持中断正在运行的模型进程。
- UI 未跑浏览器截图验收；本轮只做了 `tsc -b`、生产构建与接口测试。

## 线上验证

- 部署作业 `1796958353488` 成功，时间戳 `20261211-110552`；`bash scripts/deploy-ops.sh` 返回 `deployed: https://spark.badhope.top/`。
- 登录后 `GET /api/status` 返回 `version=1.5.34`、`model=Agents-A1`、`workdir=/workspace`。
- 未登录 `GET /api/autopilot` 返回 401；管理员登录后返回 `runs=0`、`root=/workspace/.spark/autopilot`。
- 生产入口 `assets/index-B-DJeNPB.js` 内可检出 `api/autopilot` 与“Autopilot 运行”文案。
- 生产主模型仍是 `Agents-A1`；本轮没有改线上模型路由，避免把测试模型直接推给现网。
