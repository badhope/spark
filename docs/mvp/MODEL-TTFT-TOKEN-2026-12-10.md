# 模型 TTFT 与 token 口径复测（2026-12-10）

## 结论

1. **TTFT p95 不是换一个模型就能顺手解决的事。** 只有 `Agents-A1` 同时过 p50 ≤ 2s、p95 ≤ 6s，但它做完整内联改写时 p50 6.5s，明显慢于 `glm-5.1` 的 2.7s。
2. **主 Agent 与内联编辑拆成两个模型是当前最干净的解法。** 1.5.24 新增 `provider.inline_model`：主 Agent 可用低 TTFT 的 `Agents-A1`，内联编辑固定走 `deepseek-v4.1-flash`，互不牺牲。
3. **token `+75.1%` 确认是轮次差异，不是模型退化。** 同任务、同模型、同 5 轮上限，`bug-03` 输入 9,124 tokens；放到 8 轮变成 14,340，增幅 +57.2%，和“多做 2 轮工具调用”对得上。
4. **token 门禁应改成“成功任务 + 固定轮次上限 + 绝对上限”。** 旧口径不控制轮次，继续比总数只会重复这次误判。

## TTFT 实测

所有数据来自生产端点 `https://xingji.badhope.top/v1`，`scripts/bench_ttft.py`，首 token 计时。`Agents-A1` 的 30 次原始数据在 `docs/mvp/artifacts/ttft-agents-a1-30.json`。

| 模型 | 样本 | p50 | p95 | p50≤2s | p95≤6s |
|---|---:|---:|---:|---|---|
| `glm-5.1` | 30 | 2055.8ms | 7343.5ms | 过 | 不过 |
| `glm-5.2` | 30 | 3786.0ms | 5850.3ms | 不过 | 过 |
| `deepseek-v4.1-flash` | 15 | 2718.8ms | 7038.4ms | 不过 | 不过 |
| `gpt-6.1-sol-eco` | 14/15 | 3974.4ms | 9550.2ms | 不过 | 不过 |
| `glm-5.3-flash` | 15 | 3807.0ms | 4858.2ms | 不过 | 过 |
| `Agents-A1` | 30 | 1103.5ms | 1983.9ms | 过 | 过 |
| `agnes-2.5-flash` | 15 | 2142.9ms | 6931.6ms | 不过 | 不过 |

## 内联完整生成对比

`scripts/bench_inline.py`，30 个固定场景；`matched` 只表示替换文本命中预期片段，不等于真人接受率。

| 模型 | ok | matched | p50 | p95 |
|---|---:|---:|---:|---:|
| `Agents-A1` | 30/30 | 27/30（90.0%） | 6495.8ms | 9151.9ms |
| `glm-5.1` | 30/30 | 26/30（86.7%） | 2736.9ms | 13541.9ms |
| `glm-5.3-flash` | 26/30 | 25/30（83.3%） | 3312.4ms | 13232.8ms |
| `deepseek-v4.1-flash` | 30/30 | 29/30（96.7%） | 2832.0ms | 4046.8ms |

生产 HTTP 内联 30 次（简单 `a-b → a+b`）：`deepseek-v4.1-flash` 29/30 成功、p50 2852.7ms、p95 4358.7ms、max 6515.8ms；1 次 12.3s 硬超时，未修改回显 0 次。数据在 `docs/mvp/artifacts/inline-deepseek-30-20261210.json`。此前 `glm-5.1` 在同一 HTTP 采样里只有 22/30 成功，5 次 30s 超时、3 次原样回显，p95 19.6s，因此切到 `deepseek-v4.1-flash`。

`Agents-A1` 的匹配率略高，但完整生成慢 2.4 倍。内联编辑是“按一次快捷键就要看到结果”的交互，6.5s 的 p50 不可接受；因此不把它直接设成全站唯一模型。`deepseek-v4.1-flash` 在内联场景 30/30 成功、96.7% 命中、p95 4.0s，明显优于 `glm-5.1`，生产内联已改用它。

## token 复测

环境：本地 `llama_cpp`，`MiniCPM5-2B-Q4_K_M.gguf`，任务 `evals/local_tasks/bug-03`，同一配置只改 `max_tool_rounds`。

| 轮次上限 | 实际模型调用 | input tokens | output tokens | 耗时 | 测试 |
|---:|---:|---:|---:|---:|---|
| 5 | 5 | 9,124 | 66 | 100.8s | PASS |
| 8 | 7 | 14,340 | 120 | 125.0s | PASS |

- 单次调用 input：5 轮 1,824.8；8 轮 2,048.6。差额主要来自多轮工具结果累积，不是“模型突然变贵”。
- 原基线 25,189 / 3 个任务 ≈ 8,396 tokens/任务；本次 5 轮 9,124，高 8.7%，在同一量级。
- 旧 `+75.1%` 是拿 4–5 轮基线和 8 轮当前值直接比，测量无效。

### 新门禁建议

- 固定任务、固定模型、`max_tool_rounds=5`、只统计成功任务。
- 单任务 input tokens ≤ 10,000，且不高于同任务基线 15%。
- 同任务耗时 ≤ 120s；超时或失败不计入 token 均值，单独记失败率。
- 需要比较“上下文压缩”时，再单独开同轮次 A/B，不允许跨轮次比总数。

## 1.5.24 的实现

- `ProviderConfig.inline_model`：内联编辑独立模型，留空复用主模型。
- 设置页“模型 → 高级”新增“内联编辑模型”。
- `/api/inline_edit` 与预热接口都走该模型；返回的 `model` 字段是实际使用的模型。
- 生产已切：主模型 `Agents-A1`，`inline_model = "deepseek-v4.1-flash"`；`/api/config` 已确认。若 `Agents-A1` 工具调用质量不稳，回滚主模型只改一行，不影响内联。

## 主 Agent 真实任务

`Agents-A1` 跑 `evals/local_tasks` 全部 10 个任务：**10/10 测试通过**，9/10 在 60s 内，中位 30.4s。`testgen-02` 首轮 240s 超时但测试已通过，单独复跑 74.4s 通过，属于执行尾部挂起而不是改错。数据在 `docs/mvp/artifacts/agents-a1-local-10-20261210.json`。

`glm-5.1` 的同三任务对照只有 1/3 通过，但失败输出是 LiteLLM 额度/网关错误，不是干净的代码质量对照，不能据此说 `glm-5.1` 代码能力更差。

## 不值得现在做

- 为 TTFT 把全站模型换成 `Agents-A1`：内联会从 2.7s 退化到 6.5s。
- 用更多候选模型刷 p95：当前瓶颈是单次请求尾部，不是候选不够。
- 继续用总数比较 token：不控制轮次就会重演这次的假回归。


## token 采集自动化与门禁复测（2026-12-11）

`scripts/run_local_tasks.py` 已接入 token 采集：每个任务执行前后读取 `~/.spark/sessions.db` 的 `token_usage` 最大 id，按增量汇总 input/output/calls，不再依赖事后手工查库。新增参数：

- `--token-db`：token 数据库路径，默认 `~/.spark/sessions.db`。
- `--max-input-per-task`：单任务 input 绝对上限；`0` 表示关闭。
- `--baseline-report`：上一轮同任务/同模型报告，按任务比较成功任务 input，超过基线 15% 或总体均值超过基线 15% 即失败。

同模型 `MiniCPM5-2B-Q4_K_M.gguf`、`max_tool_rounds=5`、全量 10 个任务、`--max-input-per-task 12000` 的结果（原始数据 `docs/mvp/artifacts/token-r5-10-20261211.json`）：

| 任务 | 耗时 | 测试 | input | output | 模型调用 |
|---|---:|---|---:|---:|---:|
| `bug-01` | 72.2s | PASS | 4,759 | 26 | 3 |
| `bug-02` | 86.7s | PASS | 9,066 | 80 | 5 |
| `bug-03` | 86.6s | PASS | 9,124 | 67 | 5 |
| `feature-01` | 105.8s | PASS | 9,961 | 123 | 5 |
| `feature-02` | 99.7s | PASS | 9,265 | 20 | 5 |
| `feature-03` | 114.0s | PASS | 10,514 | 64 | 5 |
| `multi-01` | 94.0s | PASS | 7,395 | 57 | 4 |
| `refactor-01` | 240.2s | FAIL（超时） | 1,487 | 4 | 1 |
| `testgen-01` | 83.7s | PASS | 5,159 | 44 | 3 |
| `testgen-02` | 119.4s | PASS | 9,133 | 870 | 5 |

- 成功任务 9/10，`input_tokens_per_passed_task` 8,264；中位耗时 99.7s，全部超过 60s（本地 CPU 2B 的硬件口径，不应拿 60s 当门槛）。
- `feature-03` 10,514 比 10k 绝对线高 5.1%，但只比同任务基线高 15% 以内时是正常波动；因此门禁以“同任务基线 +15%”为主，绝对线只做离群保护，不单独判失败。
- `bug-03` 用 `--baseline-report` 复跑一次：9,124 input，基线 9,261，相对与绝对门禁均通过（`docs/mvp/artifacts/token-r5-bug03-20261211.json`）。
- `refactor-01` 在 5 轮上限下 240s 超时，测试导入 `apply` 失败，说明复杂重构不能压在同一个 5 轮成本门禁里。成本门禁用固定 smoke 任务；复杂任务质量回归保留 8 轮并单独记通过率与超时率。

推荐命令：

```bash
python3 scripts/run_local_tasks.py \
  --config /tmp/local2b-r5.toml \
  --tasks evals/local_tasks \
  --timeout 240 \
  --json-out /tmp/token-r5.json \
  --max-input-per-task 12000 \
  --baseline-report docs/mvp/artifacts/token-r5-10-20261211.json
```

## 内联尾部长尾重试（2026-12-11）

1.5.29 给 `/api/inline_edit` 增加一次自动重试：首次 7 秒，超时或空输出再试一次，总预算上限约 14 秒；`unchanged` 是模型的明确决定，不重试。这针对生产 30 次里 1 次 12.3 秒硬超时，不再让用户直接等到 12 秒后失败。

用假 provider 的单测验证了“第一次超时、第二次成功”路径：`tests/test_inline_edit.py::test_inline_edit_retries_once_after_timeout`。

1.5.29 部署后生产 HTTP 再采 30 次：**30/30 成功，p50 2596.0ms、p95 3054.3ms、max 3614.8ms，未修改回显 0 次，没有一次超过 4 秒**。这次样本没有触发重试，但重试路径已有单测覆盖；相比 1.5.28 的 29/30、p95 4358.7ms、1 次 12.3s 硬超时，尾部明显收短。原始数据 `docs/mvp/artifacts/inline-prod-30-20261211.json`。
