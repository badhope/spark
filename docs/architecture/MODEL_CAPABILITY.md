# M1 模型能力契约

> 用户口中的“L1：推理与结构化输出”在 Spark 里不另开横向层。
> `docs/architecture/LAYERS.md` 的 L1 已经是平台基础（config/paths/logging），
> 直接复用会撞 import-linter。这里把它命名为 **M1（Model Capability）**：
> 一张纵向契约，L0 定义、L3 执行、L6/L7 展示，不改变现有 L0–L9 编号。

## 1. 这一层到底解决什么

M1 只回答三个问题：

1. 这个模型**能不能**原生调工具？
2. 这个模型**支持多深**的推理档？
3. 这个模型**用哪种**结构化输出通道，上下文窗口多大？

它不回答：

- 这次操作**允不允许**做 —— 那是审批/权限面（`sessions.approval_mode`）。
- 这次该**给它看什么** —— 那是上下文面（L2/L3）。
- 这次该**怎么编排** —— 那是计划/工具/子代理层。

三者正交。能力探测结果绝不能写进审批模式，审批模式也不能替代能力判断。

## 2. 契约形状

`src/spark/capabilities.py`：

```python
class ModelCapabilities(BaseModel):
    reasoning_levels: list[Literal["low", "medium", "high"]]
    default_reasoning: Literal["low", "medium", "high"]
    native_tools: bool
    structured_output: Literal["json", "json_schema", "tool", "none"]
    context_window: int | None
```

语义：

- `reasoning_levels=[]`：端点半点 `effort` 参数都不收。Spark 直接不发
  `reasoning_effort`，不再靠一次 400 去试错。
- `default_reasoning`：请求档不被模型支持时的回落点；再不行取第一个支持档。
  这是 Codex `ensure_reasoning_effort_supported` + `resolve_reasoning_effort`
  的最小版：**先校验，再归一化，不把非法档发给上游**。
- `native_tools=false`：Provider 不发送 tools schema；改走统一提示词工具协议
  （schema 进 system prompt，`<tool_call>` 解析回 `ToolCall`）。本地 GGUF
  与远端 text-only 端点共用 `providers/prompt_tools.py`，不是降级为纯聊天。
- `structured_output`：只服务 plan/分类/记忆/压缩等控制面节点；聊天正文永远
  是自然语言，不整段 JSON 化。
- `context_window`：模型真实窗口。`SparkConfig.effective_context_tokens` 优先
  用它，否则回落全局 `context.max_context_tokens`。

挂载点：

```
ModelProfile.capabilities  ──激活──▶  ProviderConfig.capabilities
                                      │
Provider.normalized_call(tools, effort)│  structured.complete(capabilities=...)
                                      │
                         status.capabilities（L6） / 模型卡（L7）
```

## 3. 参考实现各取什么

### Codex：模型目录 + 严格能力校验

- `codex-rs/protocol/src/openai_models.rs` 的 `ModelInfo` 把
  `default_reasoning_effort`、`supported_reasoning_efforts`、
  `supports_reasoning_effort_updates`、`tool_mode`、
  `supports_parallel_tool_calls`、`context_window` 都放在模型元数据里；
- `catalog_selection.rs` 的 `ensure_reasoning_effort_supported` 对不支持的档
  直接报错，而不是静默发送；
- `exec --output-schema` 把最终响应 schema 作为请求的一等参数，并用
  `strict` 让 Responses API 校验；
- 每轮 `turn_metadata` 记录实际 effort 与请求参数，方便回放。

Spark 取：**模型级能力表 + 请求前归一化 + Provider span 可观测**。
不取：完整模型目录服务、服务层目录下发——Spark 的档案是本地配置，不需要
维护一份远端 catalog。

### ZCode：per-model option spec + provider 参数映射

- 模型配置里有 `optionSpecs.reasoningLevel.values`（该模型可选档）和
  `map`（把 `reasoningLevel` 变成请求字段的受限表达式）；
- 按 API 格式分派：OpenAI Responses 用 `reasoning.effort`，Chat-compatible 用
  `reasoning_effort / thinking / enable_thinking`，Anthropic-compatible 用
  `thinking / output_config.effort`；
- UI 只列模型支持的档；选了不支持的档会提示“Select a reasoning effort
  supported by this model”；
- `tool_stream=True` 让工具参数与文本/推理同流返回，降低等待。

Spark 取：**模型只展示自己支持的档 + Provider 层做参数分派**。
不取：通用 CEL 映射引擎。Spark 目前只有 LiteLLM 一条 OpenAI-compatible 传输，
把映射写死在 Provider 里比引入表达式编译器更短、更可测；未来出现第三种协议
时，再在 `ModelCapabilities` 后面加一个可选的 `reasoning_map` 即可。

### 业界的结构化输出三档

- **JSON Schema 严格模式**：OpenAI `response_format: {type: json_schema, strict: true}`
  在解码层约束必填字段/枚举；函数调用也可 `strict`。
- **工具即 schema**：Anthropic 用 `input_schema` 定义工具参数，`tool_choice`
  决定 auto/any/tool/none；Codex 的 plan 工具也是同一思路。
- **约束解码**：Outlines/llama.cpp 把 JSON Schema 编译成 grammar，在采样层
  屏蔽非法 token；本地模型最可靠。
- **校验-修复**：Instructor 用 Pydantic 校验，把错误回灌给模型重试。

Spark 的 `structured_output` 直接对应前三档的可用子集：

| 值 | instructor mode | 适用 |
|---|---|---|
| `json` | `JSON` | 所有 OpenAI-compatible，兼容最广 |
| `json_schema` | `JSON_SCHEMA`（strict） | 原生支持 response_format 的端点 |
| `tool` | `TOOLS` | 原生函数调用稳定的端点 |
| `none` | 直接抛错 | 明确不承诺结构化的模型 |

第四档“校验-修复”不单独开关：instructor 已经内建 repair loop，Spark 只保留
`max_retries` 与失败后的旧 JSON 解析兜底。

## 4. 为什么这样最短、又完整

- **一个模型**（`ModelCapabilities`）而不是四套布尔字段散在 provider/config/UI；
- **一个归一化入口**（`Provider.normalized_call`）：重试、fallback、子代理都走
  同一条规则，不会某条路径漏掉；
- **一个结构化入口**（`structured.complete(capabilities=...)`）：调用方不用知道
  instructor mode 的名字；
- **一个窗口入口**（`effective_context_tokens`）：压缩、状态、上下文画像不再各算各的；
- **不做**：模型目录服务、CEL 编译器、token 级 grammar、聊天正文 JSON 化。
  这些是“更完整”但当前不需要的成本。

## 5. 给下一层留下的接口

- L2 上下文：读 `context_window`，决定 compact 阈值与历史预算；
- L3 工具路由：读 `native_tools`，决定原生 schema / 提示词工具 / 纯聊天；
- L3 编排：读 `reasoning_levels` + `default_reasoning`，按任务难度选档；
  M4 的实际路由与失败升档见 `docs/architecture/REASONING_ROUTER.md`；
- L5 记忆/计划：读 `structured_output`，决定走 JSON / 工具 / 直接降级；
- L6/L7：只展示模型真实支持的能力，不显示无效开关。

## 6. 验收

`tests/test_model_capabilities.py` 覆盖：

- 未知模型保守推断（不发 effort）、推理模型显式支持；
- 请求档不被支持时归一化到 default/first；
- `native_tools=false` 时请求体 `tools=None`，且提示词协议能解析出 `ToolCall`；
- DeepSeek thinking budget 跟随归一化后的档；
- `structured_output` → instructor mode，`none` 在联网前失败；
- 档案激活把 capabilities/context_window 同步到运行时；
- M4 路由的固定档/空能力/失败升档见 `tests/test_reasoning.py`、`tests/test_loop.py`。
