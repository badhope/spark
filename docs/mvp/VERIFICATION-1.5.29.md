# 1.5.29 验收：token 采集门禁 + 内联尾部长尾重试

日期：2026-12-11

## 变更

- `scripts/run_local_tasks.py` 直接采集 `~/.spark/sessions.db` 的 `token_usage` 增量，报告每个任务的 input/output/模型调用数。
- 新增 `--token-db`、`--max-input-per-task`、`--baseline-report`：支持单任务绝对上限，以及同任务/同模型相对基线的 15% 门禁。
- `/api/inline_edit` 首次 7 秒超时或空输出后自动重试一次，总预算约 14 秒；原样回显 `unchanged` 不重试。

## 本地验证

- 非 UI 全量回归：**2230 passed, 17 skipped, 3 warnings**（464.9 秒；此前一次 4 个版本测试失败是因为版本号在测试运行中被更新，非代码回归）。
- 浏览器 UI 全量：**49 passed**（8 个文件，273.5 秒）。
- 改动文件 `ruff check`：通过；`tests/test_inline_edit.py`：16 passed。
- `web npm run build`：未改前端，沿用 1.5.28 产物。

## token 复测

同模型 `MiniCPM5-2B-Q4_K_M.gguf`、`max_tool_rounds=5`、全量 10 个任务：

- 成功 9/10，`input_tokens_per_passed_task` 8,264，中位耗时 99.7s。
- `feature-03` 10,514 input，超过 10k 绝对线 5.1%；按同任务基线 +15% 的相对门禁可通过。
- `refactor-01` 240s 超时，说明复杂重构不能塞进 5 轮成本门禁；成本门禁固定用 smoke 任务，复杂任务单独保留 8 轮质量回归。
- `bug-03` 用基线报告复跑：9,124 vs 基线 9,261，门禁通过。

原始数据：

- `docs/mvp/artifacts/token-r5-10-20261211.json`
- `docs/mvp/artifacts/token-r5-bug03-20261211.json`

## 线上验证

- 部署时间戳 `20261211-011231`；生产 `/api/status` 返回 `version=1.5.29`。
- 生产 `/api/config`：主模型 `Agents-A1`，`inline_model = "deepseek-v4.1-flash"`。
- 生产内联 HTTP 30 次：**30/30 成功，p50 2596.0ms、p95 3054.3ms、max 3614.8ms，未修改回显 0 次，0 次超过 4 秒**。原始数据 `docs/mvp/artifacts/inline-prod-30-20261211.json`。
- 生产内联响应已带 `attempts` / `attempt_latency_ms`；抽查一次为 `attempts=1`，重试路径单测通过。

## 未完成

- 真人内联接受率仍未测，`matched` 不能替代。
- `Agents-A1` 主 Agent 样本仍偏小；`testgen-02` 首轮 240s 尾部仍需观察。
- 5 轮成本门禁只覆盖 smoke 任务，复杂任务需单独 8 轮质量门禁。
