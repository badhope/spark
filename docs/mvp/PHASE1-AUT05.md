# Phase 1 AUT-05 外部仓库基准

> **2026-12-10 审计修订：** “单任务 20+ 回合”这条门禁口径错误。本基准用 `--max-turns 4`，每个任务实际 2 轮，根本没有测到 20+ 回合；把“20+ 模型回合”当成长任务质量指标也会鼓励空转。有用的数字是 pass@1 15/21（71.4%）和失败原因（240s 超时、模型 500、重复工具调用）。长任务门禁应改为“20+ 工具调用、3+ 文件、预算内成功、可恢复”，不是数模型回合。详见 `GATE-AUDIT-2026-12-10.md`。

> 日期：2026-12-10。模型：`glm-5.3-flash`（免费线路三模型额度均已耗尽，使用账户内 flash 兜底；网关未返回账单，`cost_usd=0.0`，金额无法核算）。任务：21 个故障注入任务，3 个外部仓库。执行：本地 2 worker，逐任务干净复制；`--max-turns 4 --turn-timeout 240 --task-timeout 720`。

## 结果

| 任务 | 仓库 | 状态 | 轮次 | 测试通过 | 耗时 | 失败原因（原文摘要） |
|---|---|---|---:|---|---:|---|
| `itsdangerous-01` | itsdangerous | ✅ passed | 2 | True | 249.3s | 独立测试通过，交付复核完成 |
| `itsdangerous-02` | itsdangerous | ✅ passed | 2 | True | 288.5s | 独立测试通过，交付复核完成 |
| `itsdangerous-03` | itsdangerous | ✅ passed | 2 | True | 274.4s | 独立测试通过，交付复核完成 |
| `itsdangerous-04` | itsdangerous | ✅ passed | 2 | True | 293.2s | 独立测试通过，交付复核完成 |
| `itsdangerous-06` | itsdangerous | ✅ passed | 2 | True | 154.7s | 独立测试通过，交付复核完成 |
| `itsdangerous-05` | itsdangerous | ✅ passed | 2 | True | 301.5s | 独立测试通过，交付复核完成 |
| `itsdangerous-07` | itsdangerous | ✅ passed | 2 | True | 404.6s | 独立测试通过，交付复核完成 |
| `click-01` | click | ❌ failed | 2 | True | 493.0s | 连续 2 轮模型/运行错误，最后错误：turn exceeded total runtime of 240s |
| `click-02` | click | ❌ failed | 2 | False | 494.7s | 连续 2 轮模型/运行错误，最后错误：turn exceeded total runtime of 240s |
| `click-03` | click | ❌ failed | 2 | True | 425.6s | 连续 2 轮模型/运行错误，最后错误：模型重复调用同一个工具 |
| `click-04` | click | ✅ passed | 2 | True | 263.2s | 独立测试通过，交付复核完成 |
| `click-05` | click | ✅ passed | 2 | True | 278.7s | 独立测试通过，交付复核完成 |
| `click-06` | click | ❌ failed | 2 | False | 494.5s | 连续 2 轮模型/运行错误，最后错误：turn exceeded total runtime of 240s |
| `click-07` | click | ✅ passed | 2 | True | 386.4s | 独立测试通过，交付复核完成 |
| `jsonlog-02` | jsonlog | ✅ passed | 2 | True | 162.9s | 独立测试通过，交付复核完成 |
| `jsonlog-01` | jsonlog | ✅ passed | 2 | True | 390.1s | 独立测试通过，交付复核完成 |
| `jsonlog-03` | jsonlog | ❌ failed | 2 | True | 492.9s | 连续 2 轮模型/运行错误，最后错误：turn exceeded total runtime of 240s |
| `jsonlog-04` | jsonlog | ❌ failed | 2 | True | 491.5s | 连续 2 轮模型/运行错误，最后错误：turn exceeded total runtime of 240s |
| `jsonlog-05` | jsonlog | ✅ passed | 2 | True | 477.0s | 独立测试通过，交付复核完成 |
| `jsonlog-06` | jsonlog | ✅ passed | 2 | True | 382.3s | 独立测试通过，交付复核完成 |
| `jsonlog-07` | jsonlog | ✅ passed | 2 | True | 370.7s | 独立测试通过，交付复核完成 |

## 汇总

- **pass@1：15/21 = 71.4%**（首次运行；不把重试后通过算作 pass@1）。
- 失败基线：21/21 初始测试失败（本轮已逐任务确认）。
- 测试已转绿但审计/运行失败：4 个（`click-01`、`click-03`、`jsonlog-03`、`jsonlog-04`）。
- 测试未转绿且运行失败：2 个（`click-02`、`click-06`）。
- 仓库维度：itsdangerous 7/7、click 3/7、jsonlog 5/7。
- 耗时：全量中位数 **382.3s**，均值 **360.5s**，最短 154.7s，最长 494.7s；21 任务累计 **126.2 分钟**（2 worker 墙钟约一半）。
- 所有失败信息均为 `turn exceeded total runtime of 240s`、模型 500/连接错误、重复工具调用；没有“测试仍失败代码错误”作为唯一原因。`click-02`/`click-06` 的测试未绿发生在模型 500/超时之后，不能归因为代码能力。

## 口径说明

- 这 21 个任务是**故障注入任务**，不是单个 20+ 轮长任务；总计 42 个执行轮次。若把“20+ 回合”严格解释为单任务 20+ 轮，本基准不满足该条，需另建长任务。
- `pass@1` 与 Phase 0 的 30 任务饱和矩阵不可直接比较；Phase 0 30/30 是另一套简单任务。本报告的 baseline 是“任务初始失败”，不是“另一模型基线”。
- 免费模型 `bailu-2.7-free`、`glm-5.3-free`、`kimi-k3.1-pro-free` 当日额度均耗尽；免费额度 0 点重置。本次没有把 429 失败算成 Agent 代码失败。

## 复跑命令

```bash
python3 /tmp/run_aut05_local.py
# 任务源：/tmp/aut05-local/aut05-tasks
# 结果：/tmp/aut05-results-flash.json
# 日志：/tmp/aut05-logs-flash/*.ndjson
```
