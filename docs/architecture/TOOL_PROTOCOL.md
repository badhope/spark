# 工具协议路由（M3）

> 目标：模型端只认识一种工具调用结果，传输层可以原生 tools，也可以纯文本。
> 不新增第二套工具循环；所有调用仍走 `AgentLoop → ToolRegistry → 审批/沙箱`。

## 1. 两种传输，一个入口

| 能力 | 传输 | 实现 |
| --- | --- | --- |
| `native_tools=true` | OpenAI `tools` 字段 | `OpenAICompatProvider._stream_impl` 聚合原生 `tool_calls` |
| `native_tools=false` | system prompt 中的 schema + `<tool_call>JSON</tool_call>` | `providers/prompt_tools.py`，Provider 侧缓冲后解析 |

`ModelCapabilities.native_tools` 是唯一开关。没有原生 tools 时，Provider 不再
把 schema 塞进请求的 `tools` 字段，而是把同一批 schema 渲染进 system prompt；
历史里的 assistant `tool_calls` 和 `role=tool` 结果也会转成文本协议，避免端点
因为不认识原生字段直接 400。模型幻觉出的工具名会被 schema 白名单过滤。

llama.cpp 复用同一套 `render/parse/format`，不再维护第二份 XML 解析器。

## 2. 并行工具调用

一轮 assistant 消息里的多个工具调用，只有**全部是纯本地只读工具**时才并发：

- 并发集合：`READONLY_TOOLS` 去掉 `ask_user`/`update_plan`（会阻塞或改 UI）、
  网络类 `web_search`/`pr_*`/`repo_context`（远程延迟和取消语义隔离）。
- 最多 4 路并发；`tool_start` 先全部发出，`gather` 后按原始调用顺序持久化
  `tool_end` 和 tool 消息，保证 assistant/tool 配对和刷新回放稳定。
- 写文件、shell、browser、task、审批类调用仍逐条执行；混合轮次整体退回串行，
  不做“部分并发”导致审批/事件顺序不可预测。

## 3. 工具结果预算

单条结果的 8% usable 上限仍保留；一轮多个结果再加总预算：

- 当前轮工具结果合计不超过 usable 的 **35%**；
- 更早历史工具结果合计不超过 **20%**；
- 分配采用 water-fill：短结果保留全文，大结果平分剩余；避免 N 个并行结果把
  8% 单条上限乘成 N 份。

超过阈值的单条结果仍会先落盘 `.spark/tool-outputs`，上下文只留预览指针。

## 4. 回归

```bash
.venv/bin/python -m pytest \
  tests/test_prompt_tools.py tests/test_prompt_tool_http_e2e.py \
  tests/test_local_models.py tests/test_loop.py tests/test_context_budget.py -q
```
