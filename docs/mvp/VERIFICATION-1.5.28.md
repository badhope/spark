# 1.5.28 验收：内联独立模型 + TTFT/token 复测

日期：2026-12-10

## 变更

- 新增 `provider.inline_model`，内联编辑和预热可走独立模型。
- 模型原样回显选区时返回 `ok=false` / `unchanged=true`，不再把“没改”当成功；围栏内旁白、以及“先回显旧代码再写解释再给新代码”的旁白都会剥离。
- 设置页“模型 → 高级”可填写内联编辑模型；留空复用主模型。
- `/api/inline_edit` 返回实际使用的 `model`。
- 内联单次调用硬超时 12s，避免网关挂起时客户端等 30s。
- 生产内联改用 `deepseek-v4.1-flash`；30 次 HTTP 实测 29/30 成功、p50 2.85s、p95 4.36s、未修改回显 0 次。

## 本地验证

- 非 UI 全量回归：**2208 passed, 17 skipped**（7 分 22 秒）；8 个浏览器 UI 文件未跑，不能算全仓全绿。
- `tests/test_provider_config.py`、`tests/test_inline_edit.py`、`tests/test_p1_provider_resilience.py`：相关回归通过。
- `web npm run build`：通过。
- `Agents-A1` 跑 `evals/local_tasks` 全部 10 个任务：10/10 测试通过，9/10 在 60s 内，中位 30.4s；`testgen-02` 首轮 240s 超时后单独复跑 74.4s 通过。

## 线上验证

- 生产 `/api/config`：主模型 `Agents-A1`，`inline_model = "deepseek-v4.1-flash"`。
- `Agents-A1` TTFT 30 次：p50 1103.5ms、p95 1983.9ms，双过。
- 生产内联 HTTP 30 次：29/30 成功，p50 2852.7ms、p95 4358.7ms，未修改回显 0 次；1 次 12.3s 硬超时。

## 未完成

- 真人内联接受率仍未测，`matched` 不能替代。
- 8 个浏览器 UI 测试文件未跑；非 UI 全量已绿。
- 内联仍有约 3% 的硬超时，需要客户端重试或服务端二次回退。
- `Agents-A1` 10 个任务样本仍偏小，后续用真实仓库任务继续观察。
