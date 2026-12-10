# 1.5.30 验收：模型流式停顿保护

日期：2026-12-11

## 变更

- `provider.stream_stall_timeout_sec`（默认 30s）：流式请求在指定秒数内没有任何 chunk，立即中止并切后备模型。
- 开流本身也受同一超时保护，覆盖“网关只回响应头、不吐首 token”的情况。
- 存在 `fallback_models` 时，同一模型最多重试一次就切换；无后备链时保留原重试次数。
- 停顿发生在首个可见输出之前才切换后备；已输出部分内容后停顿会如实报错，不拼接第二份回答。

## 为什么改

上一轮 `testgen-02` 在 240s 任务超时里出现过“测试已通过但进程未返回”，而模型请求本身有 120s 超时；主模型 + 后备各等一次就正好 240s。先用 `show_metrics` 复跑一次正常样本：48.1s 完成、5 轮模型调用、首轮 TTFT 11.8s，说明正常路径没有固定 240s 卡点，问题在异常尾部的超时叠加。现在把单次开流/无 chunk 的等待压到 30s，并限制后备链下的重复重试。

## 本地验证

- `tests/test_p1_provider_resilience.py`：11 passed，覆盖停顿切后备、开流超时、后备链重试上限、429 立即切换。
- `tests/test_provider_config.py`：8 passed，覆盖配置传递与写盘。
- 非 UI 全量：**2234 passed, 17 skipped, 3 warnings**（564.0 秒）。
- 浏览器 UI 全量：**49 passed, 39 warnings**（447.3 秒）。
- 生产端点短请求 `spark exec '只回复 OK'`：正常返回 `OK`，流式守卫未破坏正常路径。

## 线上验证

- 部署时间戳 `20261211-034714`；生产 `/api/status` 返回 `version=1.5.30`。
- 生产 `/api/config`：主模型 `Agents-A1`，`inline_model = "deepseek-v4.1-flash"`。
- 生产 `POST /api/chat` 发“只回复 OK”：正常流式返回 reasoning_delta 与 `OK`，没有触发停顿保护，正常路径未被破坏。

## 边界

- 30s 是停顿保护，不是正常 TTFT 目标；正常生产 TTFT 仍在 1–2s。
- 如果推理模型确实需要超过 30s 才吐首 token，需要在 `provider.stream_stall_timeout_sec` 调大；默认面向编码任务。
- 已输出部分内容后不自动重试，避免把两段回答拼进同一个文件或会话。
