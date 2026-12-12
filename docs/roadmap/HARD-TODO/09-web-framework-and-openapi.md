# Web 框架与 OpenAPI 生成客户端

> 状态：未完成，硬边界；不是“装个 FastAPI 就完事”。  
> 目标：把 `ThreadingHTTPServer` 手写路由/SSE 迁到 ASGI 生态，并让前端 `api.ts` 由同一份 OpenAPI 合同生成。两项必须一起验收，避免只换半套。

## 为什么进难做目录

1. **Web 服务端不是普通 CRUD**：`src/spark/web/routes.py`（约 1544 行）同时处理静态文件、JSON、SSE、PTY、鉴权、配对、Ops、远程 token、CSRF。换框架若丢掉任何一条，远程/手机/部署会直接坏。
2. **合同缺口大**：`src/spark/web/api_spec.py` 目前只声明 8 个 GET；`web/src/api.ts` 约 1195 行、78 个导出函数、约 62 个端点。只生成 8 个 GET 不叫“替换客户端”。
3. **不能双维护**：如果先换 `api.ts` 再补合同，会多出一套临时手写类型；如果先换服务端再补前端，会同时改协议和 UI，定位困难。

## 当前事实

- 服务端：`ThreadingHTTPServer` + `web/routes.py` + `web/sse.py`；`web/api_spec.py` 只做合同声明，不接管运行时。
- 前端：`api.ts` 的 `fetchWithTimeout` / `readJson` 是唯一请求入口；`api-types.ts` 只覆盖 8 个 GET。
- 已有生态：`pyproject.toml` 的 `platform` extra 已声明 FastAPI/uvicorn/`sse-starlette`；前端可加 `openapi-typescript` + `openapi-fetch`。
- 相关审计：`docs/roadmap/FRAMEWORK-REUSE-AUDIT-2026-12-12.md`。

## 进入条件

- 先冻结一份**完整** OpenAPI 3.1 合同：所有 `/api/*` GET/POST、SSE 事件元数据、错误体、鉴权与 CSRF 头。
- 选定迁移顺序：GET → POST → SSE/PTY；每一步都能独立回退。
- 准备真实回归集：loopback 免 token、远程 `X-Spark-Token`、CSRF、配对领取、会话租约、SSE 断线重连、Ops 部署。

## 最小可交付

1. **合同扩展**：`api_spec.py` 覆盖全部端点；CI 生成 `web/src/api-schema.d.ts`，构建时校验合同与实现路径一致。
2. **ASGI 双栈外壳**：Starlette/FastAPI 挂现有 handler 适配器，静态文件/健康检查先切；旧 `ThreadingHTTPServer` 保留回退开关。
3. **GET 迁移**：status/config/models/memory/sessions/checkpoints/history/search 走新栈，前端改用 `openapi-fetch` 的只读客户端；写操作暂留旧栈。
4. **POST/SSE 迁移**：按鉴权、设置、聊天流、PTY 分组迁移；`sse-starlette` 替换手写 `sse.py`，保留事件名/重连语义。
5. **删除旧路径**：只有全量 UI/远程/部署回归通过后才删 `routes.py`/`sse.py` 的旧分支；保留一个版本的 feature flag。

## 验收标准

- 同一份合同生成的前端客户端覆盖所有实际调用；`api.ts` 不再出现手写路径字面量（或只剩极少数文件上传/PTY 特例）。
- `tests/test_ui_browser.py` 全量通过；远程配对、CSRF、loopback、SSE 重连、PTY 定向测试通过。
- 生产 `https://spark.badhope.top/` 部署后，手机/桌面登录、发消息、审批、设置保存、终端、文件、检查点均可用。
- 失败可回退：旧栈开关打开后 5 分钟内恢复，不依赖数据库回滚。

## 不做什么

- 不为了“用框架”重写审批、沙箱、租约、配对语义；这些仍由 Spark 掌握。
- 不在同一 PR 里同时改协议、UI 和部署脚本。
- 不把只生成 8 个 GET 的客户端称为“已迁移”。
