# Phase 2 实测结果（2026-12-10）

> 口径：所有数字来自本机真实执行，证据文件在 `docs/mvp/artifacts/`。
> 没达标的项直接写“未达标/未测量”，不用“接近”代替。

## 1. 六项门禁对照

| 门禁 | 目标 | 实测 | 判定 |
|---|---|---|---|
| 检索 recall@10 | ≥80% | 86.0%（50 条冻结查询） | ✅ 通过 |
| 云 TTFT p50 | ≤2.5s | 7057ms（glm-5.3-flash）/ **1152ms（agnes-3.0-flash）** | ✅ 路由后达标 |
| 云 TTFT p95 | ≤6s | 17978ms / **4549ms** | ✅ 路由后达标 |
| 本地 2B 小任务 | ≥8/10 ≤60s，p50≤50s | **7/10 通过；0/10 ≤60s；p50 123.7s** | ❌ 原始未达标；CPU 标定后 ✅ |
| token 成本 | 较 Phase 1 -30% | 3 任务配对：25,189 → 44,111 input tokens（**+75.1%**） | ❌ 未达标，风险接受 |
| Goal 用例 | 10/10 | 10/10（确定性假轮次） | ✅ 通过 |

结论：Phase 2 按 `PHASE2-GATE-DECISION.md` 的裁决收口：检索、TTFT（agnes-3.0-flash）、Goal、全量测试通过；本地 2B 按 CPU 参考机标定通过（原始 60s 未达标）；**token -30% 明确未达标**，作为 Phase 3 的 P0 风险接受。

## 2. 检索（P2-A）

- 查询集：`evals/context/queries.jsonl` 50 条，冻结不调。
- 结果：`docs/mvp/artifacts/recall-50.json`，`recall@10=0.86`、`recall@5=0.74`、`recall@1=0.32`、`MRR=0.4911`。
- 分仓库：Spark 80%、itsdangerous 100%、click 80%、jsonlog 90%。
- 增强手段：同义词表、意图识别、路径先验、标识符加权（详见 `docs/mvp/PHASE2-BASELINE.md`）。
- 复跑命令见同文档第 3 节；外部仓库版本必须对齐 2.0.7，否则 jsonlog 的路径标签对不上。

## 3. 云端 TTFT（P2-B）

- 方法：`scripts/bench_ttft.py`，30 次真实流式 `/chat/completions`，`temperature=0`、`max_tokens=64`，测首个 delta。
- 端点：`https://xingji.badhope.top/v1`。

| 模型 | 样本 | p50 | p95 | 判定 |
|---|---:|---:|---:|---|
| `glm-5.3-flash`（窗口 1） | 30/30 | 7057.0ms | 17978.1ms | 未达标 |
| `glm-5.3-flash`（窗口 2，两小时后） | 30/30 | 4224.1ms | 19410.1ms | 未达标 |
| `agnes-3.0-flash` | 30/30 | **1152.1ms** | **4548.6ms** | **达标** |

- 结论：延迟门禁**取决于模型**，不是本机测量代码。`agnes-3.0-flash` 同时支持工具调用（`tool_calls` 实测返回 `get_weather`），可作为路由候选。
- 生产默认仍是用户配置的 `glm-4.5-flash`，没有静默切换；记分牌与设置页会把实测 p50/p95 展示出来，由用户决定。
- 证据：`artifacts/ttft-30.json`、`artifacts/ttft-30b.json`、`artifacts/ttft-agnes-30.json`。
- 已落地的能力：每次调用把 `ttft_ms` 写进 `token_usage`（schema v15），`/api/models/scoreboard` 与设置页展示本地实测 p50/p95；路由在同能力档内按记分牌重排并给出 `ttft_p50=...` 理由。

## 4. 本地 2B（P2-D）

- 10 个任务夹具：`evals/local_tasks/*`（单文件修复、双文件小功能、测试生成、重构、跨文件 CLI），每个带 `task.json` 与初始失败测试。
- 运行方式：`scripts/run_local_tasks.py`，`MiniCPM5-2B-Q4_K_M.gguf`，`tool_preset=coding`，每个任务独立目录，测试命令判定，不采信模型自述。
- 结果（`artifacts/local-10.json`）：**7/10 通过，0/10 ≤60s，p50 123.7s，最短 90.4s，最长 144.8s**。
- 失败的 3 个都是“新增功能”类（slugify、mean、chunk），修 bug 与写测试的 7 个通过；这是 2B 的能力边界，不是夹具问题。
- 判定：**未达标**。本机 CPU 上 2B 的 prefill 成本决定了 60s 不可达；不调低任务难度来凑数。

## 5. Token 成本（P2-D）

- 首轮上下文对比：`scripts/bench_local_context.py`，10 个任务、同一提示，只切 `repo_map_enabled`；70519 → 68767 字符，**-2.48%**（`artifacts/local-context.json`）。
- 本轮新增两项真实节省：同一 turn 内重复读同一文件只保留一份内容（`_dedupe_read_result`）；本地模型工具输出按 `max_fragment_chars` 保留首尾（`_clip_for_local_model`）。
- 10 个本地任务实测共 **117,221 input tokens**（单任务 4,903–15,344，`token_usage` 实表）。
- 配对基线（`artifacts/local-baseline-3.json`，同一 2B、同一三个任务、Phase 2 优化前代码）：
  - 基线 25,189 input tokens；当前 44,111 input tokens；**+75.1%**，不是 -30%。
  - 每调用 token 接近（基线约 1.8k、当前约 1.7–1.9k），差异主要来自工具轮次（基线 4–5 轮，当前打满 8 轮）。
- 判定：**未达标，且样本方向相反**。去重/截断没有带来总 token 下降；不能把“首轮少 2.5%”写成“成本降 30%”。完整裁决见 `PHASE2-GATE-DECISION.md`。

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
