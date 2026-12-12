# Spark 生态复用与框架替换审计（2026-12-12，1.5.46）

> 目标不是“再找几个库装上”，而是判断哪些手写代码应该继续保留，哪些应该交给协议、SDK 或成熟框架。
> 口径：**能在不改变行为的前提下删掉一整类重复，才算替换成功；只换名字、不减少维护面的，不算。**

## 0. 结论

**Spark 已经站在一套成熟生态上**：MCP 用官方 Python SDK，ACP 用 `agent-client-protocol`，模型层用 LiteLLM，结构化输出用 Instructor，工作流/检查点用 LangGraph，压缩用 LlamaIndex，向量库用 ChromaDB，浏览器用 Playwright，前端 Markdown/高亮/虚拟列表/画布/状态分别用 react-markdown、highlight.js、TanStack Virtual、React Flow、Zustand。

这轮真正该动的不是“把能换的都换一遍”，而是三类：

1. **已经手写了三遍的协议消费端**：SSE 客户端。
2. **已经复制了两三遍的小工具**：复制按钮、diff 检测、diff 渲染、余弦、CRLF/BOM 文本读写。
3. **少数应该交给官方 SDK/框架、但迁移成本高的边界**：A2A server 已切到官方 SDK；Web 路由/SSE 服务端、前端 API 客户端仍待迁移。

第 1、2 类已在本轮处理；第 3 类列了优先级，不假装已经做完。

## 1. 本轮已替换/合并

| 项目 | 原状 | 处理 | 结果 |
| --- | --- | --- | --- |
| 前端 SSE 解析 | `streamChat`、`followSessionEvents`、`TerminalPanel` 三份手写 reader：各自处理 `\n\n`、`data:`、abort，且都不完整支持多行 data/id/event | 新增 `web/src/lib/sse.ts`，底层改用 `eventsource-parser@4.1.3` 的 `EventSourceParserStream` | 三个调用方共用 45 行封装；SSE 分帧/CRLF/多行 data/id 交给维护中的解析器；abort 只保留一条清理路径 |
| 复制按钮 | `MessageItem`、`ToolBlock`、`Markdown` 三份 `useCopy`/copy timer | 新增 `web/src/lib/useCopy.ts` | 删掉 3 份重复计时与剪贴板逻辑 |
| diff 检测 | `Markdown`、`ToolBlock` 各一份 `looksLikeDiff` | 收口到 `DiffView.tsx` 导出 | 两处调用同一判定 |
| diff 渲染 | `Markdown` 自带一个简易 `DiffBlock`，`DiffView` 另有一套完整解析/行号/统计 | Markdown 的 diff 代码块直接渲染 `DiffView` | 删掉 `DiffBlock` 与 `markdown.diffBlock` 文案；diff 只有一套视图 |
| 余弦相似度 | `knowledge._cosine` 与 `memory.store.cosine` 各一份 6 行实现 | 新增 `src/spark/mathutil.py`，两处复用 | 删掉两份公式；`memory.store.cosine` 的公开导出保留 |
| UTF-8/BOM/CRLF 读写 | `lsp.workspace.read_text` 与 `tools.fs._decode_file` 各一份 | 新增 `src/spark/textio.py`，两边复用 | 文件工具与 LSP 编辑共享同一 round-trip 规则 |

新增依赖只有 `eventsource-parser@^4.1.3`（前端）。后端没有新增依赖。

### 为什么 SSE 用依赖而不是继续手写

SSE 看起来只是“按空行切”，实际要处理 CRLF、跨 chunk 的边界、多行 `data:`、`id:`、注释、`event:` 和 abort 清理。三份手写实现已经出现差异，继续在业务组件里维护只会扩大漂移。`eventsource-parser` 是 Vercel AI SDK 等同类项目使用的解析器；替换后业务侧只保留“帧 → JSON → 回调”这一层。

## 2. 明确查过、但决定不替换的

| 位置 | 为什么保留手写 |
| --- | --- |
| `lsp/client.py`（497 行） | 不是通用 RPC：需要按 Content-Length 读 stdout、单请求串行、拒绝 `workspace/applyEdit` 以强制走 Spark 审批/沙箱。换成通用 JSON-RPC 框架会削弱这层安全边界；模块头已写明理由 |
| `knowledge.py` / `semantic_index.py` / `memory/store.py` 的 BM25 | 三套数据模型不同（文档块 / 代码块 / 记忆行），共用公式只有几行；抽公共 BM25 会让调用方都依赖同一索引结构，反而增加耦合 |
| `i18n.ts`（约 1.6k 行词典） | 运行时零依赖、构建期有 key 门禁；1150 个 key 的静态词典比引 i18next + 语言包加载更轻，迁移收益不在“少代码” |
| `jsonio.py`、`asyncutil.py`、`textutil.py` | 都是十几到几十行的边界工具；换成 atomicwrites/anyio/jieba 会增加依赖或改变启动/线程语义，收益小于风险 |
| `icons.tsx`（326 行） | 是品牌图标集，不是通用图标缺失；换 lucide 会改变视觉识别，且需要逐项校对 |
| `relay.py`（932 行） | 是 Spark 自己的 NAT 穿透 rendezvous，协议/密钥/流式语义都是产品特定的；没有可直接替换的通用库 |
| 自定义 `/api` 错误体、CSRF、loopback 信任 | 与现有 `ThreadingHTTPServer`、远程配对、Ops 部署绑定；在 Web 框架迁移前单独换没有意义 |

## 2.5 再深入：只做了一半、只覆盖一条路径的

这些不是“没做”，而是**已经有一个能跑的小实现，但只覆盖了完整能力的一角**。A2A 已在本轮补成完整 SDK；其余按收益排。

| 位置 | 现在只做到 | 完整能力/依赖 | 判断 |
| --- | --- | --- | --- |
| `a2a_server.py` | 手写 JSON-RPC、TaskStore、SSE、v0.3 帧 | 官方 `a2a-sdk` 1.4.1：v1.0 + v0.3 兼容、TaskStore、SSE、错误码、Agent Card | **本轮已完成** |
| `focusTrap.ts` + 13 处弹层 | 全局 MutationObserver + Tab 循环；Esc/滚动锁/焦点返回各弹窗自己处理 | 原生 `<dialog>` 自带 top layer、focus trap、Esc、backdrop；复杂组合可用 Radix Dialog | 下一项高价值替换；先迁 ConfirmDialog + McpRegistryModal |
| `DiffView.parseDiff` | 基础 unified diff；对 binary/rename/`\ No newline` 等边界不完整 | `parse-diff` 0.14：完整文件/hunk/行号解析，自带类型 | 候选；当前已覆盖常见 git diff，等边界 bug 再换 |
| `web/api_spec.py` + `api.ts` | 合同只声明 8 个 GET；前端 60+ 端点手工包装 | OpenAPI 全量合同 + `openapi-typescript`/`openapi-fetch` 生成 | 前置是扩合同；不是直接换客户端 |
| `CommandPalette.tsx` | 子串过滤 + 上下键 + 手写分组 | `cmdk`：过滤、键盘、分组、异步命令、可访问性 | 体验可换，但包体 +80 KB；非必要不先动 |
| `Toast.tsx` | 单条定时器 + 手写堆叠 | `sonner`：队列、promise toast、暂停、富交互 | 当前无缺陷；不换 |
| `icons.tsx` | 品牌需要的 SVG 子集 | `lucide-react` 全量图标 | 会改变视觉识别；保留 |

**判断规则**：如果一个小实现已经覆盖 90% 真实输入，且替换会引入明显包体/视觉/协议风险，就保留并写清边界；如果它只覆盖一条路径、却在多个调用方复制，就换成 SDK/框架。A2A 属于后者，`focusTrap` 和 `parseDiff` 是下一批候选。

## 3. 应该换、按优先级推进

### P0（已落地）：A2A server → 官方 `a2a-sdk`

- 已完成：`src/spark/a2a_server.py` 从 467 行手写 JSON-RPC/TaskStore/SSE 改为官方 `a2a-sdk 1.4.1` 的 `AgentExecutor` + `DefaultRequestHandler` + Starlette/uvicorn；Spark 只保留 `AgentLoop` → A2A artifact 适配。
- 协议：v1.0 主路径 `SendMessage` / `SendStreamingMessage` / `GetTask`；同一端点保留 v0.3 兼容的 `message/send` / `message/stream` / `tasks/get`；`/.well-known/agent-card.json` 为 v1.0 卡，`/agent.json` 保留 v0.3 旧卡。
- 依赖：新增可选 extra `a2a = ["a2a-sdk[http-server]>=1.4.1,<2.0"]`，不安装不影响 Web/CLI/TUI；未安装时 `tests/test_a2a_server.py` 自动跳过。
- 验证：A2A 12 项测试通过（卡片、v1.0 发送、v0.3 发送/流式/tasks/get、ping、错误码）；全量 pytest：**2344 passed, 17 skipped**（含 A2A）。
- 仍由 Spark 掌握：`contextId → AgentLoop` 会话复用、审批模式、工作目录与沙箱；协议帧和任务存储不再自己维护。

### P1：Web 服务端 → Starlette/FastAPI + `sse-starlette`

- 现状：`web/routes.py` 1544 行手写路由，`web/sse.py` 314 行手写 SSE，`ThreadingHTTPServer` 承担静态文件、JSON、SSE、PTY、鉴权。
- 已有基础：`web/api_spec.py` 199 行已经用 Pydantic/FastAPI 声明了 8 个 GET 合同；`pyproject.toml` 的 `platform` extra 已有 FastAPI/uvicorn/`sse-starlette`。
- 收益：中间件、路由匹配、请求校验、OpenAPI、SSE、静态文件、异常处理都交给 ASGI 生态；`routes.py` 的大量分支可以删。
- 风险/成本：最高。必须保持 loopback 免 token、远程 `X-Spark-Token`、CSRF、配对、PTY、断线重连、Ops 部署全部不变；不能一次性重写。
- 建议：先做“ASGI 外壳 + 现有 handler 适配器”的双栈，逐组迁 GET，再迁 POST/SSE；`api_spec.py` 扩成完整合同后再动前端。

### P1：前端 `api.ts` → OpenAPI 生成客户端

- 现状：`web/src/api.ts` 1195 行、78 个导出函数、约 62 个字面量端点；`api-types.ts` 只生成了 8 个 GET 的类型。
- 生态：`openapi-typescript` + `openapi-fetch`（或 `orval`）可以从合同生成路径、参数、响应类型，避免前后端各维护一套。
- 收益：删掉大量手写 `fetchWithTimeout + readJson` 包装；端点/类型漂移在构建期暴露。
- 前置：先把 `web/api_spec.py` 从 8 个 GET 扩到全部写操作与 SSE 元数据；否则生成器只能覆盖一小半。
- 风险/成本：中。生成器接入 CI 后，合同变更必须走 codegen；需要决定生成物是否入库。
- 建议：这是 Web 框架迁移的前置投资，不是替代品。

### P2：弹窗/焦点层 → 原生 `<dialog>` 或 Radix Dialog

- 现状：`focusTrap.ts` 96 行全局 MutationObserver + Tab 循环；12 处 `fixed inset-0` 手写遮罩，Esc/滚动锁/焦点返回各自处理。
- 生态：原生 `<dialog>` 已提供 focus trap、Esc、backdrop、顶层渲染；需要复杂组合时用 Radix `Dialog`/`AlertDialog`。
- 收益：删掉全局 DOM 观察器；嵌套弹窗、移动端滚动锁、焦点返回更可靠。
- 风险/成本：中。每个弹窗的布局/动画/测试都要回归；建议先迁移 `ConfirmDialog` 和 `McpRegistryModal`，验证后再批量。
- 不建议一次性全换。

### P2：Command Palette → `cmdk`；Toast → `sonner`

- `CommandPalette.tsx` 294 行，手写过滤/上下键/选中态；`cmdk` 是这类交互的成熟实现，但会引入约 80 KB 未压缩依赖，且现有分组/异步命令需要适配。
- `Toast.tsx` 71 行，手写计时器/堆叠；`sonner` 更完整，但 174 KB 未压缩，当前 toast 没有明显缺陷。
- 结论：**先不换**。只有出现“需要 promise toast / 队列 / 富交互”时再评估，避免为了换而换。

### P3：`DiffView.parseDiff` → `parse-diff`

- 现状：约 65 行手写 unified diff 解析，已覆盖 file/header/hunk/context/add/remove 与行号。
- 生态：`parse-diff@0.14.0`，39 KB 未压缩、自带类型，直接给行号。
- 收益：边界格式（binary/rename/`\ No newline`）更稳；成本是新增一个小依赖，且现有渲染映射仍要写。
- 结论：**候选，不急**。当前解析器有测试与真实工具输出覆盖，先保留；等出现解析 bug 再换。

## 4. 建议的推进顺序

1. **扩 OpenAPI 合同**，同时把前端 `api.ts` 逐步切到生成客户端。
2. **Starlette/FastAPI 双栈迁移**，按 GET → POST → SSE/PTY 分组迁，保留旧栈回退。
3. **原生 `<dialog>` 迁移弹窗**，先做确认框/注册表两个。
4. 最后才评估 `cmdk`、`sonner`、`parse-diff` 这类“体验/体积”替换。

核心原则：**协议层优先用 SDK，Web 层优先用框架，前端优先用生成物；业务编排和安全边界继续自己掌握。** 不要为了“少写几行”把审批、沙箱、远程鉴权这些 Spark 的差异点交给不理解的库。

## 5. 验证

- 前端 `npm run build` 通过；i18n 门禁 `1150 keys aligned, 1074 t() calls resolved`。
- `eventsource-parser` 接入后用独立 Node 流验证：跨 chunk CRLF、多行 `data:`、`id:`、`[DONE]` 均正确。
- 后端相关回归：`65 passed`（`test_textio.py`、文件分页、LSP 工具、知识库、记忆）。
- 全量 pytest：`2343 passed, 17 skipped, 3 warnings in 1122.30s`（2360 items）。
- `npm run lint`：通过（顺手清掉 `AutopilotPanel` 一处既存 `Boolean(row.ok)` 冗余转换）。
