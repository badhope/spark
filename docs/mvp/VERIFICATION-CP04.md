# CP-04 长任务闭环 v1 验收记录

日期：2026-12-03
分支：`mvp/1.0`
范围：Goal 计划-执行-验收、失败回滚、队列预算；本轮补“人工介入次数可统计”和“单任务跨 20+ 回合”的验收证据。

## 已交付

### 1. 人工介入次数

- `TurnMetrics` 新增 `interventions`，通过 `mark_intervention()` 计数。
- `_run_tool` 包装层观察到 `approval_needed` 时计数；审批请求没有真正发生时不加。
- `snapshot()` 输出 `interventions`，随每次 turn 的 `metrics` 事件和 `store.append_turn_metric` 持久化。

### 2. 20+ 回合自动续跑

新增 `test_goal_can_run_twenty_extra_turns_without_reapproval`：

- 设置 `goal_auto_turns=20`，Mock provider 下发起一个活跃 Goal；
- 单次 `/api/chat/stream` 请求内产生 **20 次 `goal_auto_continue`**；
- `turn_end` ≥ 21（首轮 + 20 个自动续跑轮）；
- 每轮 `metrics.interventions == 0`，即自动续跑没有触发审批；
- Goal 仍保持活跃，未提前收口。

### 3. 失败回滚与恢复

沿用并复跑现有链路：

- `test_auto_checkpoint_and_rollback_e2e`：写文件 → turn 结束自动 checkpoint → 修改 → rollback 恢复 v1。
- `test_turn_recovery.py`：审批挂起后新进程同库 resume；正常 turn 清理 checkpoint；丢弃挂起 turn 时登记与 checkpoint 一并清理。
- 队列/预算沿用既有 `queue_daily_cost_usd`、`queue_workers`、`max_session_cost_usd`；本轮没有做队列压测，不把配置存在当成容量证明。

## 测试

| 范围 | 结果 |
| --- | --- |
| `test_web_slash_commands.py`（含 21 轮自动续跑） | **10 passed**（20.13s） |
| 检查点回滚 + 崩溃恢复 | **6 passed**（9.84s） |
| `test_turn_metrics.py`（含 interventions） | **2 passed**（11.02s） |

## 边界

- 20+ 回合验收使用 Mock provider，证明的是 Agent/Goal 循环与审批计数，不是真实模型的复杂任务成功率。
- 自动续跑仍受 `goal_auto_turns ≤ 20` 的显式上限约束；不是无上限无人值守。
- 失败回滚验证的是工作区快照恢复，不包含外部副作用（已发送请求、已写远端仓库）的补偿。
- 队列预算只有单测/配置校验，没有多任务并发压测。
