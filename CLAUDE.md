# Spark — AI Coding Agent

浏览器原生、跨平台的 AI 编程应用。当前只保留 Python 运行时 + React Web + 可选 CLI/TUI；不发布 VSCode 扩展，不依赖线上服务器。

## 当前基线

- 分支：`refactor/platform-cleanup`
- 服务器：已下线；不要执行部署、重启或“线上验证”。
- 前端：`web/src/`，React + Vite + Zustand + Tailwind；对话优先 IA。
- 边缘候选：`services/gateway/`，Go 1.23，尚未切 nginx。
- 许可证：PolyForm Noncommercial 1.0.0；商用需单独授权，详见 `COMMERCIAL-LICENSE.md`。

## 架构入口

- `src/spark/web/server.py` — Python HTTP 入口；路由在 `routes.py`，状态在 `state.py`，SSE 在 `sse.py`。
- `src/spark/core/loop.py` — 经典 ReAct 循环；LangGraph 路径在 `graph.py`。
- `src/spark/tools/registry.py` — 内建工具 + MCP 动态工具，dispatch table 模式。
- `src/spark/tools/mcp_bridge.py` — 官方 MCP SDK（`mcp` 包），支持 stdio/sse/streamable_http。
- `src/spark/memory/store.py` — ChromaDB 向量记忆；会话 FTS5 索引在 `src/spark/store.py`。
- `src/spark/providers/openai_compat.py` — LiteLLM 统一 LLM 调用层，含指数退避重试。
- `src/spark/pty/` — 真 PTY 终端后端。
- `web/src/` — React + Zustand 前端。
- `docs/architecture/LAYERS.md` — L0-L9 积木分层；`MODULE_MAP.md` 是逐模块映射；`LANGUAGE_MATRIX.md` 是迁移判据；`docs/rebuild/BUILD_ORDER.md` 是重建顺序。

## 关键约定

1. **日志**：所有模块使用 `logging.getLogger(__name__)`，禁止 `print()`。
2. **异常**：禁止 bare `except:` 或 `except Exception: pass`；关键路径至少 `logger.warning`。
3. **类型**：Pydantic v2；控制 `type: ignore`，平台差异处必须注释。
4. **TOML**：用 `tomlkit`，不手搓字符串。
5. **MCP**：用官方 `mcp` SDK，不手写 JSON-RPC。
6. **前端**：通用组件优先 Radix/shadcn、lucide、cmdk、sonner、RHF+zod、i18next；不要再手写第二套。
7. **不恢复**：VSCode 扩展、GitHub 自动部署/自动合并/镜像、线上服务器依赖。

## 验证命令（本地）

```bash
# Python 语法/风格（按改动范围）
ruff check src/spark/
python -m pytest tests/ -q

# 前端
cd web && npm run build

# Go 网关（仅在改 services/gateway 时）
cd services/gateway && go test ./...
```

## 构建与发布

- 不要求 PyInstaller 本地验证；原生包发布链已删除。
- 前端构建写回 `src/spark/web/dist/`，提交时连同产物一起提交。
- 需要打包时用 `python -m build`；不声称产 Windows `.exe`。

## 工具开发

新增工具时：
1. 在 `tools/` 下实现工具函数（Pydantic Args 模型 + `ToolResult` 返回）；
2. 在 `tools/registry.py` 注册；
3. 添加对应契约/回归测试。

## 安全

- 沙箱：`sandbox.py` 命令过滤 + `policy.py` 权限规则。
- 审计：`core/loop.py` 记录 tool name+args+elapsed+ok（早退分支除外）。
- 脱敏：`sanitize.py` 正则 + 密钥 tuple 双重过滤。
