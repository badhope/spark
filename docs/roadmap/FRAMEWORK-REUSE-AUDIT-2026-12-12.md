# Spark 生态复用与框架替换审计（2026-12-12，1.5.47）

> 目标不是“再找几个库装上”，而是判断哪些手写代码应该继续保留，哪些应该交给协议、SDK 或成熟框架。
> 口径：**能在不改变行为的前提下删掉一整类重复，才算替换成功；只换名字、不减少维护面的，不算。**

## 0. 结论

**Spark 已经站在一套成熟生态上**：MCP 用官方 Python SDK，ACP 用 `agent-client-protocol`，模型层用 LiteLLM，结构化输出用 Instructor，工作流/检查点用 LangGraph，压缩用 LlamaIndex，向量库用 ChromaDB，浏览器用 Playwright，A2A 用官方 `a2a-sdk`。

前端不再是“所有轮子都手写”：Markdown/高亮/虚拟列表/画布/状态/SSE 解析分别用 react-markdown、highlight.js、TanStack Virtual、React Flow、Zustand、eventsource-parser；本轮又把弹窗、diff 解析、命令面板、Toast、通用图标切到原生 `<dialog>`、`parse-diff`、`cmdk`、`sonner`、`lucide-react`。

仍然没做完的只有两类硬边界，已单独登记到 `docs/roadmap/HARD-TODO/09-web-framework-and-openapi.md`：

1. **Web 服务端**：`routes.py` + `sse.py` 仍是手写 `ThreadingHTTPServer`，迁 Starlette/FastAPI 要同时保住 loopback 免 token、CSRF、配对、PTY、断线重连与 Ops 部署。
2. **前端 API 客户端**：`api.ts` 仍是手写函数集合，前置是先把 `api_spec.py` 从 8 个 GET 扩成完整 OpenAPI 合同。

## 1. 已替换/合并（跨两轮）

| 项目 | 原状 | 处理 | 结果 |
| --- | --- | --- | --- |
| 前端 SSE 解析 | `streamChat`、`followSessionEvents`、`TerminalPanel` 三份手写 reader | `web/src/lib/sse.ts` + `eventsource-parser@4.1.3` | 三个调用方共用一层；CRLF/多行 data/id/event/abort 交给解析器 |
| 复制按钮 | `MessageItem`、`ToolBlock`、`Markdown` 三份 timer | `web/src/lib/useCopy.ts` | 三处共用一条剪贴板与计时逻辑 |
| diff 检测 | `Markdown`、`ToolBlock` 各一份 `looksLikeDiff` | 收口到 `DiffView.tsx` 导出 | 两处同一判定 |
| diff 渲染/解析 | `Markdown` 自带简易 `DiffBlock`；`DiffView` 65 行手写 unified diff parser | Markdown 代码块直接渲染 `DiffView`；解析改 `parse-diff@0.14.0` | 删掉第二套 diff 视图与手写 parser；文件/rename/binary/`\ No newline` 等边界交给库 |
| 弹窗/焦点层 | `focusTrap.ts` 96 行全局 MutationObserver + Tab 循环；13 处 `fixed inset-0` 各自处理 Esc/遮罩/焦点 | 新增 `web/src/components/Modal.tsx`，基于原生 `<dialog>` + `createPortal`；迁移 13 个弹层 | 删除 `focusTrap.ts` 与 `useGlobalFocusTrap`；top layer、焦点陷阱、Esc、焦点恢复由浏览器负责 |
| 命令面板 | `CommandPalette.tsx` 手写输入过滤、上下键、选中态 | `cmdk@^1.1.1` + 现有命令注册表 | 过滤/键盘/分组/可访问性交给库；命令数据仍由 Spark 掌握 |
| Toast | `Toast.tsx` 71 行定时器 + 手写堆叠 | `sonner@^2.0.8`；`uiStore.pushToast` 直接调用 `toast.*` | 队列、暂停、自动关闭、aria-live 交给库；业务侧只保留 i18n key |
| 通用图标 | `icons.tsx` 326 行手写 SVG，约 48 个导出 | `lucide-react@^0.545.0` 包装层，保留品牌 `IconSpark` | 通用图标不再手绘；品牌渐变星芒保持自有绘制 |
| 设置页重开 | 每次重新挂载只有 spinner，真实内容要等 `/api/config` | 模块级配置缓存，按登录用户 id 隔离 | 第二次打开先渲染真实面板，再后台刷新；不同用户不串配置 |
| 余弦相似度 | `knowledge._cosine` 与 `memory.store.cosine` 各一份 | `src/spark/mathutil.py` | 公式只保留一份 |
| UTF-8/BOM/CRLF 读写 | `lsp.workspace.read_text` 与 `tools.fs._decode_file` 各一份 | `src/spark/textio.py` | 文件工具与 LSP 编辑共享 round-trip 规则 |

本轮新增前端依赖：`cmdk`、`parse-diff`、`sonner`、`lucide-react`。没有新增后端运行时依赖；A2A 使用可选 extra。

### 为什么这些值得换

- **弹窗**：焦点陷阱、Esc、top layer、嵌套弹层不是业务逻辑，手写版本已经出现“设置里开 MCP 注册表按 Esc 两层一起关”的真实缺陷。
- **diff**：手写 parser 对 rename/binary/`\ No newline` 等边界不完整；`parse-diff` 只负责解析，渲染与审批语义仍由 Spark 掌握。
- **Toast/图标**：调用点很多、单个实现很小，但每个调用点重复处理计时/堆叠/尺寸；换成库后只保留业务文案和品牌图标。
- **命令面板**：键盘导航、过滤、空态、可访问性容易在业务迭代中退化；`cmdk` 是这类交互的标准实现。

## 2. 明确查过、但决定不替换的

| 位置 | 为什么保留手写 |
| --- | --- |
| `lsp/client.py`（497 行） | 不是通用 RPC：按 Content-Length 读 stdout、单请求串行、拒绝 `workspace/applyEdit` 以强制走 Spark 审批/沙箱。换通用 JSON-RPC 框架会削弱安全边界 |
| `knowledge.py` / `semantic_index.py` / `memory/store.py` 的 BM25 | 三套数据模型不同（文档块 / 代码块 / 记忆行），共用公式只有几行；抽公共 BM25 会增加耦合 |
| `i18n.ts`（约 1.6k 行词典） | 运行时零依赖、构建期有 key 门禁；1150 个 key 的静态词典比 i18next + 语言包更轻，迁移收益不在“少代码” |
| `jsonio.py`、`asyncutil.py`、`textutil.py` | 十几到几十行的边界工具；换 atomicwrites/anyio/jieba 会增加依赖或改变启动/线程语义 |
| `relay.py`（932 行） | Spark 自己的 NAT 穿透 rendezvous，协议/密钥/流式语义都是产品特定的；没有可直接替换的通用库 |
| 自定义 `/api` 错误体、CSRF、loopback 信任 | 与现有 `ThreadingHTTPServer`、远程配对、Ops 部署绑定；在 Web 框架迁移前单独换没有意义 |
| `SettingsModal.tsx` 的受控表单 | 设置页是安全边界 + 即时保存 + 独立错误反馈，不是通用 CRUD；引入 RHF/zod 只会把校验分叉成两套 |

## 3. 仍待迁移的硬边界

### P1：Web 服务端 → Starlette/FastAPI + `sse-starlette`

- 现状：`web/routes.py` 1544 行手写路由，`web/sse.py` 314 行手写 SSE，`ThreadingHTTPServer` 承担静态文件、JSON、SSE、PTY、鉴权。
- 已有基础：`web/api_spec.py` 199 行用 Pydantic/FastAPI 声明了 8 个 GET 合同；`platform` extra 已有 FastAPI/uvicorn/`sse-starlette`。
- 收益：中间件、路由匹配、请求校验、OpenAPI、SSE、静态文件、异常处理交给 ASGI 生态。
- 风险/成本：最高。必须保持 loopback 免 token、远程 `X-Spark-Token`、CSRF、配对、PTY、断线重连、Ops 部署全部不变；不能一次性重写。
- 建议：先做“ASGI 外壳 + 现有 handler 适配器”的双栈，逐组迁 GET，再迁 POST/SSE；`api_spec.py` 扩成完整合同后再动前端。

### P1：前端 `api.ts` → OpenAPI 生成客户端

- 现状：`web/src/api.ts` 1195 行、78 个导出函数、约 62 个字面量端点；`api-types.ts` 只生成了 8 个 GET 的类型。
- 生态：`openapi-typescript` + `openapi-fetch`（或 `orval`）从合同生成路径、参数、响应类型，避免前后端各维护一套。
- 前置：先把 `web/api_spec.py` 从 8 个 GET 扩到全部写操作与 SSE 元数据；否则生成器只能覆盖一小半。
- 建议：先扩合同再换客户端，不要只生成 8 个 GET 就宣称“已替换”。

两项的进入条件、验收标准与回退方式见 `docs/roadmap/HARD-TODO/09-web-framework-and-openapi.md`。

## 4. 体积与取舍

- 主包：迁移前约 `132.70 kB gzip`，本轮后约 `143.61 kB gzip`；增加约 10.9 kB，主要来自 `sonner` 与 `lucide-react` 的运行时/图标。
- `CommandPalette` 懒加载 chunk：约 `5.32 kB → 58.02 kB`（gzip `2.06 → 19.95 kB`），这是 `cmdk` 的代价；只在打开命令面板时加载。
- 接受理由：省掉的是跨 13 个弹层、多个调用点的焦点/计时/键盘重复实现，换来的是可访问性与行为一致性；没有把重依赖塞进首屏对话主路径之外的常驻代码。
- 如果后续要压回体积：优先把 `CommandPalette` 改成按需动态导入（已经是），再评估 `cmdk` 是否只保留核心键盘层；不重新手写回退。

## 5. 验证

- `npm run build`：通过；i18n 门禁 `1150 keys aligned, 1076 t() calls resolved`。
- `npm run lint`：通过（无 warning）。
- `tests/test_ui_browser.py`：**24 passed**，覆盖设置全部 tab、MCP 注册表嵌套 Escape、命令面板、移动设置全屏/tab、四个空态快捷入口。
- `sonner` 真实浏览器触发：重置界面后 `[data-sonner-toaster]` 出现、toast 文案为“界面已恢复默认”。
- 后端 A2A 定向：12 passed；最终全量 pytest：**2332 passed, 18 skipped**（15:17，含 UI 全交互/浏览器/a11y）。
