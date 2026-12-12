# A2A Server（Agent2Agent 协议）

Spark 可以作为一个 **A2A Server** 被其他 agent 编排器调用。协议层由官方
[`a2a-sdk`](https://pypi.org/project/a2a-sdk/) 负责：Agent Card、JSON-RPC
envelope、TaskStore、SSE 帧和 v0.3 兼容都不再手写；Spark 只保留
`AgentLoop` → A2A artifact 的适配。

| 出口 | 协议 | 对面是谁 |
|------|------|----------|
| `spark mcp-serve` | MCP | agent（把 Spark 的工具暴露给别的 agent） |
| `spark acp` | ACP | 编辑器（Zed 等） |
| `spark a2a-serve` | **A2A** | 编排器（跨团队/跨厂商的 agent 委派） |

## 安装与启动

A2A 是可选依赖，不影响主 Web/CLI/TUI：

```bash
pip install "spark-agent[a2a]"
spark a2a-serve --workdir /your/project --port 41241
# 默认只监听 127.0.0.1；对外暴露请显式 --host 0.0.0.0 并自行评估风险
```

## 协议版本

- **v1.0（主路径）**：`SendMessage` / `SendStreamingMessage` / `GetTask`，
  请求头 `A2A-Version: 1.0`；Agent Card 使用 `supportedInterfaces`。
- **v0.3（兼容路径）**：`message/send` / `message/stream` / `tasks/get`
  在同一 `/` 端点继续可用，响应保持 v0.3 形状；`/agent.json` 仍返回旧卡。
- `/.well-known/agent-card.json` 返回 v1.0 卡；`/agent.json` 是给旧客户端的兼容卡。

## 能力边界（诚实声明）

- **Agent Card**：声明 `capabilities.streaming = true`；
  `pushNotifications = false`，推送配置请求按 SDK 错误码 `-32003` 拒绝。
- **`SendMessage` / `message/send`**：非流式——跑一个 turn，返回
  `completed` Task + 文本 artifact；同 `contextId` 复用同一 Spark 会话。
- **`SendStreamingMessage` / `message/stream`**：SSE 逐帧下发——SDK 先发
  初始 `Task`，再发 `working` 状态、增量 artifact，最后发全量替换的
  `artifact-update (append=false, lastChunk=true)` 与 `completed` 状态。
- **`GetTask` / `tasks/get`**：查任务状态；SDK 的 `InMemoryTaskStore`
  进程内保存，重启即失。
- **`ping`**：Spark 自己的连通性扩展，不属于 A2A 标准方法。
- 任务取消、推送、扩展卡等 SDK 已实现的能力按 SDK 默认行为处理；
  Spark 未声明的能力不会伪装成可用。

## 快速验证

```bash
curl http://127.0.0.1:41241/.well-known/agent-card.json

curl -X POST http://127.0.0.1:41241/ \
  -H 'Content-Type: application/json' \
  -H 'A2A-Version: 1.0' \
  -d '{
    "jsonrpc": "2.0", "id": 1, "method": "SendMessage",
    "params": {"message": {
      "messageId": "m-1", "role": "ROLE_USER",
      "parts": [{"text": "list files"}]
    }}
  }'
```

v0.3 客户端把 `method` 换成 `message/send`、`role` 换成 `user`、
`parts` 加 `{"kind":"text"}`，并让 `params.message` 带 `messageId`。

## 会话模型

每个 `contextId` 对应一个独立 Spark 会话（独立 AgentLoop，最多 64 个
LRU 复用）；`taskId` 由 SDK 分配或调用方提供，`GetTask`/`tasks/get`
可回查状态。审批模式用 `--approval` 显式指定（无人值守默认 `full-auto`）。

测试：`PYTHONPATH=src python -m pytest -q tests/test_a2a_server.py`（需要
安装 `a2a` extra；未安装时该测试自动跳过）。
