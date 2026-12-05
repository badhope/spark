# M2 上下文预算（Context Budget）

> 目标：模型请求只有一份预算账本；构建、压缩、状态与前端展示都读同一份。

## 1. 预算公式

```text
window        = effective_context_limit(cfg)          # profile 窗口优先
output_reserve = 0                  if window < 2048
               = min(8192, max(512, 10% window))       otherwise
usable        = max(1, window - output_reserve)
compact_at    = int(usable * compact_threshold)
tool_budget   = int(usable * 0.55)                    # schema cap; 0.55 leaves 45% for prompt/history
input_limit   = max(0, usable - tool_schema_tokens)
```

- `window` 仍是 `context.max_context_tokens`（profile 有更大窗口时取 profile），旧状态字段 `limit` 不变。
- `output_reserve` 给模型回复留余量；小测试窗口（200）退化为 0，避免入口即压缩。
- `tool_schema_tokens` 单独分账，不再让工具 schema 挤占历史预算。
- 工具 schema 超过 `tool_budget` 时，`ToolRegistry.schemas_for_budget()` 按“最小 coding 面 → coding 扩展 → 其余内置/MCP”顺序裁剪；正常 32k 窗口仍返回完整 79 个 schema，8k 窗口只暴露能放进 55% 预算的子集。请求、校验和上下文水位读同一份裁剪结果，registry 的 handler 不缩水。

## 2. 构建优先级

`core.context.build_context()` 从高到低保留：

1. system prompt（固定，不裁）
2. 当前轮：最后一条 `user` 到末尾（固定，不裁；单条 tool 输出按 `usable * 8%` 裁剪）
3. 所有 `summary`
4. project instructions（最多 `available * 25%`）
5. long-term memory（最多 `available * 12%`）
6. 旧历史（剩余预算；assistant(tool_calls) + 连续 tool 结果必须成组保留）
7. tool schema（单独计费）

旧历史从新到旧选择；整组放不下就整组丢弃，绝不留下孤立 `tool` 消息。过大的文本用 head/tail 二分裁剪，保留开头和结尾。

## 3. 压缩与溢出

- 每轮开始按 `compact_at` 触发一次自动压缩；边界仍回退到 user/tool 安全切点。
- Provider 返回 `context_too_long` 时，第一轮不直接报 `turn_error`：`_llm_round` 强制压缩一次、重建消息、重试一次；仍失败才把错误交给用户。
- 压缩事件带 `before_tokens`、`after_tokens`、`limit`、`usable`、`compact_at`、`trigger`，供时间线和观测使用。

## 4. 可观测

`/api/status.context` 与 SSE `context` 事件输出：

- `used`、`limit`、`percent`（兼容旧字段）
- `window`、`usable`、`output_reserve`、`tool_tokens`、`compact_at`、`input_limit`
- `segments`：system / project / memory / summary / rehydrate / history / current / tools
- `tool_count` / `tool_total`：本轮实际暴露的 schema 数与 registry 全量数；小窗口下前者小于后者
- `dropped`：旧历史条数、裁剪的 tool 输出、被压缩的 project/memory/summary/rehydrate
- 工具结果总预算：当前轮 35% usable、更早历史 20% usable，按 water-fill 分配，短结果不截断
- `overflow`：是否超过 `usable`

前端 `ContextMeter` 点击后展示同一账本，不再跳设置页；设置入口保留在面板底部。

## 5. 长任务基准

`tests/test_context_long_task.py` 用确定性 compactor 跑 40 回合、5 次强制压缩：

```bash
.venv/bin/python -m pytest tests/test_context_long_task.py -q -s
```

断言四件事：每次采样请求不超过 `usable`；摘要保留首尾关键标记；最近文件回填进入下一次请求；microcompact 确实处理了旧工具输出。基准在本地约 0.4 秒完成（不含首次 compact 模块导入），不依赖外部模型。

## 6. 兼容

- `build_messages()` 保留原签名，内部改为 `build_context().messages`。
- `ContextWindowMixin._usage()` 的 `{used, limit, percent}` 形状不变（性能/契约测试依赖）。
- `history_budget_chars` 仍在配置中，当前由 token 预算主导；`trim_recent` 保留给旧调用和测试。
