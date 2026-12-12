# Spark 代码真实性与重复实现审计（2026-12-12，1.5.46）

> 后续框架复用轮（同日）删除 `markdown.diffBlock` 后，i18n 计数为 1150 keys / 1074 调用；见 [`FRAMEWORK-REUSE-AUDIT-2026-12-12.md`](FRAMEWORK-REUSE-AUDIT-2026-12-12.md)。
> 口径：只认“生产入口能触发、调用链能闭合、失败能恢复”的实现。
> 接口存在、单测 mock 通过、文档写了，都不单独算“真正实现”。

## 0. 一句话结论

**没有发现成片的假功能或空壳模块；核心模块都有真实调用链。**
问题主要在外围：**前端 7 份重复的响应解析、3 份 tree-sitter 语言加载、几处小助手复制**，以及**测试和文档仍按旧的 7 tab / 5 页口径写**。这些已经按“删重复、留单一入口”处理。

当前仍然不能算“大厂级完整应用”的部分，不是代码造假，而是明确没做：远程持久 worker、MCP OAuth/网关、跨平台签名、原生 IDE 深度、企业多人协作、Windows/macOS 强隔离，以及 Team Canvas 的节点重跑/预算停机/人工接管。它们继续留在 `docs/roadmap/HARD-TODO/`，不按已完成计。

## 1. 全仓事实

| 指标 | 数值 |
| --- | --- |
| Python 文件 | 311 |
| Python 函数 | 3045 |
| Python 类 | 437 |
| 前端 TS/TSX 文件 | 105 |
| 精确同构非平凡函数组（审计后） | 4 |
| 前端字面量 API 端点 | 83，后端全部有对应落点 |
| 生产代码 TODO/FIXME/HARD-TODO | 0（`builtin_content` 里的 TODO 是仓库体检插件的检测规则，不是占位） |

未实现标记扫描结果：

- `src/spark/providers/mock.py::UnavailableProvider` 是**显式拒绝假回复**的占位 provider，缺 Key 时返回真实错误，不是“假装能回答”。
- `src/spark/web/_httpbase.py` 的 `NotImplementedError` 是类型契约基类，具体实现由 `routes.Handler` 覆盖。
- `src/spark/desktop.py` 的 `pass` 是非 Windows 平台跳过运行时检查。
- 没有发现“设置页有按钮、后端无 handler”的断头路；也不存在“只渲染假数据”的页面。

## 2. 模块真实性核对

| 模块 | 判断 | 真实落点与核验 | 备注 |
| --- | --- | --- | --- |
| 模型层 | 🟢 真实现 | `providers/factory.py`、`presets.py`、`openai_compat.py`；18 个预设；OpenAI 兼容端点直连；缺 Key 走 `UnavailableProvider` | 五家原生通道仍缺真实账号 E2E，属于验证缺口，不是代码空壳 |
| 上下文层 | 🟢 真实现 | `core/context_window.py`、`core/compact.py`；真实压缩、工具输出裁剪、`/compact` | tokenizer 精确对齐仍是缺口 |
| 记忆层 | 🟢 真实现 | `memory/store.py`、`memory/service.py`、`/api/memory`；1.5.46 已在生产实测 archive/restore/delete | `knowledge._cosine` 与 `memory.store.cosine` 有 6 行同构，属低风险重复 |
| 知识库 | 🟢 真实现 | `knowledge.py`；BM25 + 可选向量，真实文档导入/检索 | 与记忆共用 embedding 配置，没有第二套开关 |
| 工具层 | 🟢 真实现 | `tools/registry.py`、`tools/fs.py`、`tools/shell.py`、`browser_*`、LSP、MCP；工具执行走审批/沙箱 | 工具数量多，但未发现“注册了却永远返回成功”的假工具 |
| Agent 运行时 | 🟡 核心真实现，无人值守未闭环 | `core/loop.py`、`autopilot.py`、`workflow.py`、`teams.py`、`core/team_runner.py`；Autopilot 真实跑测试，Teams 真实写账本 | workflow / teams / autopilot 是三种不同编排语义，不是重复实现；共享 `spawn_subtask` 原语 |
| 存储/状态 | 🟢 单机真实现 | SQLite 会话/消息/检查点/队列/租约；`/api/history` 等真实读库 | 企业控制面是另一套 PostgreSQL，见下 |
| 安全/治理 | 🟡 策略真实现，OS 隔离不齐 | 六档审批、四档沙箱、deny 规则、Keyring、审计；`/api/audit` 真实读脱敏日志 | Windows/macOS 强隔离仍是 HARD-TODO |
| 观测/评测 | 🟢 有真骨架 | `otel.py`、逐轮 replay、真实 eval scorecard、交付账本 | 真实第三方仓库基准还没进每次发布门禁 |
| 入口/UI | 🟢 真实现 | Web / CLI / TUI / ACP / A2A / relay；设置页 3 组 10 页签；工作台 10 tab | 旧测试只点 7 个 tab，已补到 10 个；VS Code/JetBrains 真实 GUI 仍待环境 |
| 企业控制面 | 🟠 独立产品，非重复 | `control/` 有自己的 FastAPI、OIDC、Casbin、PostgreSQL、Office 导出，入口是 `spark enterprise` | 与主 Web 是两套 auth/存储，这是产品边界；不应为了“少代码”硬合并 |
| 分发/运维 | 🟡 能装能更，信任链未完成 | install 脚本、SHA256、SBOM、release 资产校验、`/_ops` 部署 | 签名/公证仍是 HARD-TODO |

## 3. 重复实现与处理

### 已处理（本次改动）

| 重复 | 原来 | 处理 |
| --- | --- | --- |
| tree-sitter 语言加载 | `repo_map._try_language`、`tools/symbols._load_language`、`symbol_graph._language` 三份几乎相同 | 统一到 `symbol_graph.load_language()`，带 `lru_cache`；repo-map、find_symbol、AST check 全部改走同一入口，删除约 80 行 |
| 前端响应解析 | `auditApi`、`autopilotApi`、`deliveriesApi`、`evalApi`、`hooksApi`、`teamApi`、`replayApi` 各有一份 `read`/`readXxx`，错误处理还不一致 | 统一到 `api.readJson()`；它现在同时支持 `{"error":"..."}` 和 `{"error":{"message":"..."}}`，并保留 HTTP `status` |
| 队列请求 | `queueApi` 自己用裸 `fetch`，绕过了 `fetchWithTimeout`，远程设备不会带 `X-Spark-Token`，超时/错误也没有统一处理 | 改走 `fetchWithTimeout` + `readJson`；这是真实可触发的远程队列 401/超时问题，不只是去重 |
| 设置审计助手 | `_handlers_settings._audit` 与 `_handlers_governance._audit` 各一份 | 合并到 `_handlers_common.audit_event`，调用方改为同一实现 |
| 坏配置备份 | `selfheal._backup` 与 `platform/config/loader._backup_broken_config` 同构 | 统一走 `spark.config._backup_broken_config` |
| CLI 配置组 | `config.py` 里 `config_app = typer.Typer(...)` 写了两遍 | 删掉重复赋值 |

### 保留但已知的低风险重复

| 重复 | 为什么不强行合并 |
| --- | --- |
| `knowledge._cosine` / `memory.store.cosine` | 都是 6 行纯函数；跨 knowledge/memory 建新公共模块会引入依赖方向问题。行为已有测试，保留比新建 `mathutil` 更简单 |
| `lsp.workspace.read_text` / `tools.fs._decode_file` | 5 行 UTF-8/BOM/CRLF 处理；LSP 不应依赖 tools 层，抽 `textio` 需要再改两处调用边界，收益小于风险 |
| CLI `_save` / `_store` | 2 行延迟导入包装，目的是避免 CLI 启动时拉起重模块；合并会破坏启动快路径 |

## 4. 测试与文档的“假完成”点

| 问题 | 处理 |
| --- | --- |
| `test_workbench_seven_tabs_render` 只点 7 个 tab，自动/团队/证据三个真实页签没被 UI 测试覆盖 | 改名为 `test_workbench_all_tabs_render`，补到 10 个 tab，并断言每个 tab 有非空内容 |
| `test_ui_full_interaction` 同样只点 7 个 | 补到 10 个 |
| `docs/FEATURES.md` 写 773 个 i18n key / 721 个 `t()` 调用 | 实际门禁是 1151 key / 1075 调用，已改 |
| `docs/FEATURES.md` 写 Workbench 7/8 tab、设置 5 页 16 页签 | 实际是 Workbench 10 tab、设置 3 组 10 页签，已改 |
| `docs/project/stage-gates.md` 引用已改名的测试和旧页签数 | 已同步 |

## 5. 验证

- 改动相关后端回归：`192 passed`（repo-map、symbol graph、find_symbol、inline edit、AST check、selfheal、settings、routes sweep）。
- 前端构建：`npm run build` 通过；i18n 门禁 `1151 keys aligned, 1075 t() calls resolved`。
- 静态检查：`ruff check` 通过。
- 真实浏览器 UI：`test_ui_browser` / `test_ui_full_interaction` 全部通过，Workbench 10 个 tab、设置 3 组 10 页签均实际点击并断言非空。
- 全量回归：`2341 passed, 17 skipped, 3 warnings in 1128.94s`（`PYTHONPATH=src python -m pytest -q --disable-warnings`，2358 items）。
- 类型检查仍有既存缺口：`mypy src/spark --ignore-missing-imports` 报 12 条错误（`providers/probe.py`、`core/tool_runner.py`、`providers/routing.py`、`web/_handlers_queue.py` 的 Windows `windll` 等），不在本次改动文件内；这说明“mypy 全绿”目前不成立，后续应单独收口，不能拿它当已完成门禁。

## 6. 还没做、也不应假装做了的

这些在 `HARD-TODO` 中，均有外部条件或产品决策前置：

1. 远程/持久 worker：跨机器、断线续跑、隔离、计费、幂等。
2. MCP OAuth、远程 MCP 网关、撤销治理。
3. Windows Authenticode / macOS 公证与三平台真实安装产物。
4. VS Code / JetBrains 原生深度与真实 GUI 验收。
5. 企业多人协作：共享会话、评论、任务分派、组织权限、计费。
6. Windows/macOS 强隔离。
7. Team Canvas 的节点重跑、预算停机、人工接管。
8. 程序性记忆的准确率评测、人工审核/回滚、错误流程废弃。

这些不是“代码里藏了假实现”，而是**产品化外围还没装完**。核心单机自托管工作台已经能闭环；大厂级平台还不能按完整能力对外承诺。
