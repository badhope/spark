# 1.5.31 验收：Autopilot 全模型 503 退避

## 一句话结论

Autopilot 现在把“同一轮内全模型 5xx/503”当作可恢复的模型可用性事件：默认退避 3 次（30s / 60s / 120s），不占用轮次和连续错误预算；持续不可用才失败。非 provider 错误（代码/参数/普通测试输出里的 503）不重试。

## 改动

- `AutopilotLimits` 新增 `provider_retry_limit`（默认 3，0–5）与 `provider_retry_backoff_sec`（默认 30，0–300）。
- `AutopilotState` 新增 `provider_error_retries`；每轮历史新增 `provider_retries`。旧状态文件缺字段时按 0 处理。
- `AutopilotRunner._run_turn_with_provider_retry()`：同一轮内检测模型整体 503/502/504，按 30/60/120 秒退避重试；等待前先落盘 `turn_in_progress`，进程被杀仍可 `--resume`。
- 退避不会超过 `--task-timeout` 剩余时间；`--provider-retry-limit 0` 可关闭。
- CLI 增加 `--provider-retry-limit`、`--provider-retry-backoff`；队列 Autopilot 使用默认值。
- 只匹配 provider/模型上下文中的 5xx；裸 `HTTP 503` 的测试输出不会触发模型退避。

## 验证

### 单元/CLI

- `tests/test_autopilot.py`：26 passed。新增 503 同轮重试、非 provider 错误不重试、重试上限、裸 503 不误重试。
- `tests/test_cli_autopilot.py`：4 passed；覆盖新参数已注册。

### 本地 503 端到端

用本地 OpenAI 兼容服务固定返回 503，跑真实 `spark autopilot`：

```bash
spark autopilot "修复测试" \
  --workdir /tmp/fake503-work \
  --config /tmp/fake503.toml \
  --max-turns 1 --turn-timeout 30 --task-timeout 120 \
  --provider-retry-limit 2 --provider-retry-backoff 1 --json
```

结果：

- `provider_retry` 事件 2 次，退避 1s、2s；
- 状态 `turn=1`、`provider_error_retries=2`、`consecutive_errors=1`，历史 `provider_retries=2`；
- 只消耗 1 个模型轮次；最终仍失败，因为上游持续 503 且 `max-turns=1`，符合预期。

证据：`docs/mvp/artifacts/autopilot-503-20261211/`。

### 全量

- 非 UI：`2237 passed, 17 skipped, 3 warnings`，耗时 521.20s。唯一失败是 `test_version_consistency.py` 找不到本文件；补本文档后该测试通过。除此之外无失败。
- UI：1.5.31 没有前端改动，未重跑；1.5.30 的 8 个浏览器 UI 文件 49 passed。

### 生产

- 部署时间戳 `20261211-082604`；`/api/status` 返回 `version=1.5.31`，`model=Agents-A1`、`model_actual=Agents-A1`。
- `/api/config` 仍为主模型 `Agents-A1`、内联 `deepseek-v4.1-flash`，fallback 链未变。
- 生产 `POST /api/chat` 用“只回复 OK”跑通，返回 `context` 与 `reasoning_delta` 流式事件。
- 发布提交：`b5a4bc3`（`fix: back off autopilot turns on provider-wide 5xx`）。

## 边界

- 只覆盖短暂 5xx/503 网关抖动；持续不可用仍会失败，运行器不能凭空生成结果。
- 不重试 4xx、代码错误、测试断言失败；避免把非模型问题拖成退避等待。
- 默认 3 次退避最多 210s，再加 provider 自身对每个候选的重试；长任务的总时限仍由 `--task-timeout` 兜底。
- `Agents-A1` 当前成本回执为 0，`--max-cost-usd` 的真实扣费对账仍未完成。
