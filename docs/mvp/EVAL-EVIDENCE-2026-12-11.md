# 真实评测分数卡与轨迹回放（1.5.37）

## 这块补了什么

1.5.37 不再新增一个“跑分脚本就结束”的孤岛，而是把已有真实证据接进产品：

- `GET /api/evals`：读取内置与 `.spark/evals` 下的分数卡，返回 pass@1、逐任务指标、恢复证据和失败分类。
- `GET /api/evals?id=<scorecard_id>`：返回完整分数卡。
- 右侧工作台“证据”页：上半部分查看评测卡，下半部分回放当前会话的真实 turn 轨迹。
- `scripts/build_eval_scorecard.py`：从 `run_autopilot_bench.py` 的 `report.json` 重新生成分数卡，保证数据来源可追溯。

## 内置分数卡的数据来源

`src/spark/evals/scorecards/longtask-2026-12-11.json` 由以下已提交报告聚合：

| 任务 | 类型 | 工具调用 | 改动文件 | 耗时 | 输入 token | 结果 |
|---|---|---:|---:|---:|---:|---|
| `shop-refactor` | 跨模块重构 | 22 | 5 | 81.4s | 104,154 | passed |
| `ledger-normalize` | 共用解析器统一 | 28 | 5 | 125.5s | 160,138 | passed |
| `textcase-refactor` | 多调用方重构 | 30 | 6 | 135.7s | 144,566 | passed |

- **pass@1 = 3/3 = 1.0**；这只代表这 3 个独立夹具，不代表所有编程任务。
- 三次运行测试文件零改动，最终独立 `pytest` 均通过；工具/文件/耗时取自报告，不采信模型自述。
- `shop-refactor-kill9` 单独记录恢复：真实进程第 1 轮被 `SIGKILL`，`--resume` 后 passed，恢复 1 次中断、18 次工具调用、84.9s。
- 人工介入记为 0，因为三次干净运行均为 full-auto，没有人工审批记录；这不是“所有任务都不需要人”。

**重要边界：这批分数卡来自已完成的真实运行，1.5.37 没有重新跑模型，也没有跑团队矩阵。** 它证明的是评测数据已经进入产品，而不是新的模型能力结论。

## 轨迹回放

数据来自 `$SPARK_HOME/replays/<session_id>.jsonl`（`spark.replay/1`），消费既有 `/api/replays` 与 `/api/replays/turn`：

- 列表：turn 序号、prompt、状态、耗时、工具数、模型、是否恢复轮。
- 详情：最终文本、usage、逐工具参数/结果、审批记录、错误、checkpoint id。
- 只读，不重新执行工具，不修改工作区；回放的是“当时发生了什么”，不是“现在再跑一次”。

## 失败与边界

- 内置分数卡没有失败样本，`failure_clusters` 为空；API 支持该字段，后续失败运行会按 `timeout` / `tests_failed` / `agent_failed` / `gate_failed` 聚类。
- 3 个夹具不是第三方开源仓库，未覆盖依赖安装、lockfile、复杂 CI 和历史噪声。
- `Agents-A1` 成本回执不可用，token 已记录，美元金额仍为空；不拿 0 美元冒充真实账单。
- 评测还没有接进每次发布的强制门禁；没有团队矩阵（3 个任务 × 多模型 × team 模式）的 pass@1。
- 这些边界不藏在 UI 里：分数卡详情的“已知边界”直接展示。

## 复现

```bash
# 从现有真实报告重建内置分数卡
PYTHONPATH=src python scripts/build_eval_scorecard.py \
  --reports-dir docs/mvp/artifacts/longtask \
  --out src/spark/evals/scorecards/longtask-2026-12-11.json

# 真实运行单个长任务（需要真实模型配置）
PYTHONPATH=src python scripts/run_autopilot_bench.py \
  --fixture evals/long_tasks/shop-refactor \
  --config /tmp/prod-agents-long.toml \
  --max-turns 8 --turn-timeout 240 --task-timeout 1200 \
  --min-tool-calls 20 --min-files 3
```

## 下一块

把“单 Agent 长任务分数卡”扩展成 **团队矩阵**：3 个任务 × 至少 2 个模型 × parallel/sequential，记录 pass@1、人工介入、token、失败恢复；再把分数卡接入发布门禁，低于阈值不允许发版。不能拿这次 UI/API 测试或 MockProvider 结果替代。
