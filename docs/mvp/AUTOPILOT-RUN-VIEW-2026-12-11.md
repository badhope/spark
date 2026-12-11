# Autopilot 运行视图与模型矩阵（1.5.34）

日期：2026-12-11。本轮把 `docs/AUTOPILOT.md` 第 8 节剩下的两块推进到可验收：独立运行视图，以及多模型同任务矩阵。成本对账补了“已定价/未定价”的显式字段，但没有伪造 provider 账单。

## 1. 独立运行视图

### 后端

`GET /api/autopilot` 只读扫描 `<workdir>/.spark/autopilot/*.json`，不启动新进程、不读任意路径：

| 参数 | 返回 |
|---|---|
| 无 | `{runs:[{id,run_id,session_id,status,phase,turn,started_at,updated_at,last_test_ok,last_test_command,last_summary,last_error,total_cost_usd,live}]}`，按文件 mtime 倒序 |
| `?id=<stem>` | 追加 `requirement`、`last_test_output`、`history[-20:]`；`id` 含 `/`、`\` 或前导 `.` 返回 400，文件不存在返回 404 |

`live` 只在 `status=running` 且记录里的 PID 仍存在时为 `true`。API 不返回完整 prompt 历史和工具轨迹，避免把用户代码整段带到列表页。

实现位置：`src/spark/web/_handlers_queue.py::handle_autopilot_runs`，路由在 `src/spark/web/routes.py` 的 `/api/autopilot`。

### 前端

右侧工作台新增“自动”页（`web/src/components/AutopilotPanel.tsx`），5 秒轮询：

- 列表：状态徽章、阶段、轮次、测试门、累计成本、进程在线标记；
- 展开：需求、测试命令、最近回执、失败原因、最近 5 条轮次；
- 入口：工作台页签与顶部工具菜单都能打开；
- 只读，不提供停止/恢复按钮；停止仍走 `/api/queue` 的 `cancel`，没有把未实现的进程信号伪装成按钮。

## 2. 成本回执

`scripts/run_autopilot_bench.py` 的报告新增：

- `tokens.cost_usd`：按行汇总的估算美元成本；
- `tokens.priced_calls`：有价格的调用数；
- `cost_usd`：仅当 `priced_calls == calls` 时给出数值，否则为 `null`；
- `cost_source`：`models.dev` 或 `unpriced`；
- `budget_ok` / `budget_status`：`within` / `over` / `unpriced` / `unlimited`；未定价时 `budget_ok=null`，不再把 `0.0` 当成“没花钱”。

这解决的是“账本显示 0 美元，但实际调用已经发生”的误导。provider 没有返回可对账的账单金额，真实扣费仍需要 provider 侧账单或人工配置价格表。

## 3. 多模型同任务矩阵

夹具：`/home/user/Doubao/chats/38458725767400706/model-matrix/shop5-task`，取自 `longtask-shop5-run` 的 `a1ce933` 基线，7 个测试失败、4 个通过。任务要求统一 5 个 `src/shop` 模块的折扣/税费/四舍五入，并补跨模块回归测试；测试文件允许新增，所以使用 `--allow-test-changes`。

统一参数：`max_turns=3`、`turn_timeout=300`、`task_timeout=900`、`max_tool_rounds=20`、`tool_preset=coding`、`effort=low`、无 fallback。

| 模型 | 结果 | 轮次 | 工具调用 | 变更文件 | 耗时 | token（input/output/total） | 独立测试 |
|---|---|---:|---:|---:|---:|---|---|
| `qwen3.8-max` | 通过，`threshold_ok=true` | 2 | 31 | 6 | 300.5s | 151,313 / 1,062 / 152,447 | 29 passed |
| `deepseek-v4-pro` | 通过，旧门禁 `threshold_ok=false` | 2 | 49 | 6 | 498.5s | 436,865 / 3,464 / 466,406 | 29 passed |
| `minimax-m4` | 代码通过、runner 判失败 | 2 | 24 | 6 | 645.7s | 48,544 / 224 / 99,693 | 最终 pytest exit 0（33 passed），但两轮均 300s 超时，状态 `failed` |

`deepseek-v4-pro` 的报告生成于 `--allow-test-changes` 加入之前，所以旧脚本把新增的 `tests/test_cross_module.py` 判成“测试文件被改”，`threshold_ok=false`；它的代码测试实际为 29 passed，任务本身完成。新脚本对显式要求补测试的任务使用 `--allow-test-changes`，`qwen3.8-max` 的报告已按新口径为 `true`。同一模型同任务前一跑为 127.6s / 27 次工具调用 / 106,684 token，说明当前测试端点的尾延迟波动很大，不能只看单次耗时。

`minimax-m4` 的 turn 1 在 300 秒内完成 17 次工具调用但没有产生源码 diff；turn 2 继续修复，最终 pytest 为 exit 0，但这一轮也超过 300 秒，连续两轮被判运行错误，状态为 `failed`。这是“代码功能已通过、运行器却按超时判失败”的样本：报告保留 `final_test_exit=0`，不把它改写成通过。

矩阵结论只说明这三个样本在这一个 5 模块任务上的表现，不替代第三方 `python-dotenv` 长任务基准；后者仍是 `qwen3.8-max` 唯一通过的真实上游仓库样本。

## 4. 验证

- `tests/test_routes_sweep.py::test_autopilot_run_view_http`：列表、详情、`../` 路径穿越 400、缺失 404。
- `tests/test_autopilot_bench.py`：有价/无价 token 汇总、缺失数据库返回 `None`。
- `PYTHONPATH=src python -m pytest -q tests/test_routes_sweep.py tests/test_autopilot.py tests/test_cli_autopilot.py`：94 passed。
- 前端 `npm run build`：`check:i18n` 1037 keys、`tsc -b`、`vite build` 通过。
- 全量非 UI：见 `VERIFICATION-1.5.34.md`。

## 5. 边界

- 运行视图是只读投影，不替代队列的停止/恢复；停止仍会取消排队任务，不能中断已经运行的模型进程。
- 成本仍是估算；未收录模型为 `unpriced`，`--max-cost-usd` 在这种模型上不能当作真实预算保护。
- 矩阵只覆盖一个合成仓库；真实第三方仓库仍以 `python-dotenv` v10 报告为准。
