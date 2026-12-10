# Phase 2 实测结果（2026-12-10）

> 口径：所有数字来自本机真实执行，证据文件在 `docs/mvp/artifacts/`。
> 没达标的项直接写“未达标/未测量”，不用“接近”代替。

## 1. 六项门禁对照

| 门禁 | 目标 | 实测 | 判定 |
|---|---|---|---|
| 检索 recall@10 | ≥80% | 86.0%（50 条冻结查询） | ✅ 通过 |
| 云 TTFT p50 | ≤2.5s | 7057.0ms（30 次真实流式） | ❌ 未达标 |
| 云 TTFT p95 | ≤6s | 17978.1ms | ❌ 未达标 |
| 本地 2B 小任务 | ≥8/10 ≤60s，p50≤50s | 未测出端到端数字 | ⬜ 未测量 |
| token 成本 | 较 Phase 1 -30% | 首轮上下文 -2.48%（字符口径） | ❌ 未证明 |
| Goal 用例 | 10/10 | 10/10（确定性假轮次） | ✅ 通过 |

结论：Phase 2 **未达到退出标准**，不能进入 Phase 3。两条已过（检索、Goal），三条未过/未测（TTFT、本地 2B、成本）。

## 2. 检索（P2-A）

- 查询集：`evals/context/queries.jsonl` 50 条，冻结不调。
- 结果：`docs/mvp/artifacts/recall-50.json`，`recall@10=0.86`、`recall@5=0.74`、`recall@1=0.32`、`MRR=0.4911`。
- 分仓库：Spark 80%、itsdangerous 100%、click 80%、jsonlog 90%。
- 增强手段：同义词表、意图识别、路径先验、标识符加权（详见 `docs/mvp/PHASE2-BASELINE.md`）。
- 复跑命令见同文档第 3 节；外部仓库版本必须对齐 2.0.7，否则 jsonlog 的路径标签对不上。

## 3. 云端 TTFT（P2-B）

- 方法：`scripts/bench_ttft.py`，30 次真实流式 `/chat/completions`，`temperature=0`、`max_tokens=64`，测首个 delta。
- 端点/模型：`https://xingji.badhope.top/v1` · `glm-5.3-flash`。
- 结果（`artifacts/ttft-30.json`）：30/30 成功；**p50 7057.0ms、p95 17978.1ms、均值 8860.2ms**。
- 同窗口 `glm-4.5-flash` 5 次全部 429；免费模型当日额度已耗尽，无法用“换更快模型”绕过。
- 判定：**未达标**。这是网关/供给侧的延迟，不是本机测量代码问题；报告不把它写成“接近 2.5s”。
- 已落地的能力：每次调用把 `ttft_ms` 写进 `token_usage`（schema v15），`/api/models/scoreboard` 与设置页展示本地实测 p50/p95；路由在同能力档内按记分牌重排并给出 `ttft_p50=...` 理由。

## 4. 本地 2B（P2-D）

- 10 个任务夹具已落地：`evals/local_tasks/*`（单文件修复、双文件小功能、测试生成、重构、跨文件 CLI），每个带 `task.json` 与初始失败测试。
- 现状：`spark exec --config <llama_cpp>` 在本机仍解析成 mock provider，未跑出真实端到端耗时。
- 因此：**不声称 60s 门禁通过，也不拿 mock 的耗时冒充**。下一步先修 CLI 的 provider 解析，再跑 10 个任务。

## 5. Token 成本（P2-D）

- 方法：`scripts/bench_local_context.py`，同一批 10 个任务、同一提示，只切换 `context.repo_map_enabled`，量首轮上下文**字符数**（不是账单）。
- 结果（`artifacts/local-context.json`）：70519 → 68767 字符，**-2.48%**。
- 为什么不是 -30%：真正的成本大头是工具轮次和重复上下文，不是首轮仓库地图；10 个夹具仓库又很小，地图本来就没多少字符。
- 判定：**未证明**。不把“首轮少 2.5%”写成“成本降 30%”。

## 6. Goal 自动续跑（P2-C）

- 核心：`src/spark/core/goal_runner.py`；持久化：`goals.last_run_at/stop_reason/evidence_json/auto_turns`（schema v16）。
- 10 个用例全过（`tests/test_goal_auto.py`）：完成、首轮完成、用户取消、轮次失败、需确认、连续两轮无进展、进展重置计数、预算停止、最大轮次、真实 store 持久化。
- 后台不自动开跑：`stop_reason` 非空时必须 `confirm=True`（Web 横幅点“继续”）。
- Web：`GET /api/goals`、`POST /api/goals/continue`（202 后台线程）、`GoalBanner` 横幅；同一会话重复点击返回 `already_running`。
- 口径说明：10 个用例是确定性假轮次，验证的是停止条件与持久化，不是“模型真的完成 10 个目标”。真实模型链路尚未跑。

## 7. 复跑命令

```bash
# 检索
PYTHONPATH=src python3 scripts/eval_recall.py --repo-root spark=. \
  --repo-root itsdangerous=/tmp/recallsrc/itsdangerous-2.2.0 \
  --repo-root click=/tmp/recallsrc/click-8.5.1 \
  --repo-root jsonlog=/tmp/recallsrc/python-json-logger-2.0.7 \
  --json-out /tmp/recall3.json

# TTFT（密钥只走环境变量）
SPARK_BENCH_KEY=... python3 scripts/bench_ttft.py \
  --base-url https://xingji.badhope.top/v1 --model glm-5.3-flash \
  --samples 30 --json-out /tmp/ttft-30.json

# 首轮上下文
PYTHONPATH=src python3 scripts/bench_local_context.py --json-out /tmp/local-context.json

# Goal
PYTHONPATH=src python3 -m pytest tests/test_goal_auto.py -q
```
