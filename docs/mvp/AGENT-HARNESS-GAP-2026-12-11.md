# Agent Harness 差距审计（2026-12-11）

范围：只看 Agent 本体，不把 IDE 补全、插件市场、云账号体系混进来。对标对象按“大厂已经在主路径上做”的能力取：Claude Code、Codex、Cursor、Qoder、ZCode、Devin/Manus 一类。

结论先说：**Spark 的 Agent 骨架已经不缺大件，缺的是“多 Agent 协作协议、真实评测闭环、远程持久执行”三块。** 不是再补一个工具，而是把已有 loop / task / autopilot 从“单 Agent 长任务”推进到“可编排、可证明、可托管”。

## 1. 已经对齐或在局部领先

| 层 | 现状 | 代码/证据 |
|---|---|---|
| 主循环 | 流式、工具调用、审批、压缩、检查点、取消、恢复；LangGraph 单一控制流 | `src/spark/core/`、`src/spark/graph/` |
| 长任务 | Goal 同流续跑、Autopilot build→repair→audit、独立测试门、崩溃恢复 | `src/spark/autopilot.py`、`docs/AUTOPILOT.md` |
| 工具面 | 文件/编辑/Shell/PTY/浏览器 24 工具/LSP 9 工具/Git/PR/Notebook/后台任务 | `src/spark/tools/` |
| 扩展面 | MCP stdio/sse/streamable_http、Skills、commands、hooks、插件签名 | `mcp_bridge.py`、`skills.py`、`hooks.py`、`plugins.py` |
| 上下文 | AGENTS.md、repo map、知识库 BM25+向量、长期记忆、压缩模板 | `core/context.py`、`knowledge.py`、`memory/` |
| 安全 | 6 档审批、工作区沙箱、OS 沙箱、自动审查、输出脱敏、审计 | `policy.py`、`sandbox.py`、`audit.py` |
| 入口 | Web/CLI/TUI/ACP/A2A/远程/移动布局 | `web/`、`cli.py`、`acp_server.py`、`a2a_server.py` |
| 可观测 | OTel trace/metric/log、turn metrics、交付账本、token 台账 | `otel.py`、`usage.py`、`DeliveryPanel` |

这些不是“有入口”，而是有测试和真实任务证据。比如 Autopilot 已有第三方 `python-dotenv` 上游仓库通过记录；浏览器有按域名授权、敏感站点确认、trace；检查点不依赖 Git。

## 2. 真正没做的六块

### A. Agent Teams：只有“并行子任务”，没有“团队”

现在 `task` 最多 4 个无状态子代理，`task` 之间不能通信，没有 lead/worker 角色协议，没有共享黑板，没有团队级预算/权限继承，也没有团队视图。竞品的 Experts/Workflows 已经把“谁拆任务、谁执行、谁验收、冲突怎么合”产品化。

这是最显眼的差距，也是最该先补的：不是做 Team Canvas，而是先做**团队协议 v1**——团队清单、lead 拆解、worker 简报、共享产物、预算/深度上限、逐成员 trace。

### B. 持久 / 远程执行：Autopilot 仍绑在本机单进程

当前长任务靠本机进程、SQLite 队列和状态文件；没有远程 worker、没有跨机器恢复、没有按计划触发的常驻 Agent。竞品的 Cloud Agents 把“关机也继续跑”当成默认能力。

Spark 的检查点、队列、租约已经是地基，缺的是 worker 协议和远程运行时；这块应排在 Teams 之后，否则团队编排只会放大本机单点。

### C. 工具网关治理：MCP 接得进，管得不够

已有 stdio/sse/streamable_http、registry、健康检查、allowlist；仍缺 OAuth、远程 MCP 的凭据轮换、工具级配额/成本、公共目录审核与撤销列表。竞品的 MCP 市场已经进入“安装-授权-审计-撤销”的治理阶段。

### D. 上下文/记忆的“复利”

有知识库和长期记忆，但没有把成功任务沉淀成可复用的**程序性记忆**（这类仓库该怎么改、这类测试怎么跑），也没有上下文来源面板和压缩质量评测。大厂的优势不只是窗口大，而是“越用越懂这个仓库”。

### E. 真实评测与轨迹回放

现有 `spark.evals` 主要是 MockProvider 剧本，验证的是 harness 与解析器，不是模型在真实仓库的 pass@1。第三方基准是脚本级证据，还没有进入每次发布的回归门禁；1.5.37 已补分数卡 API/工作台和当前会话轨迹回放，但团队矩阵与发布门禁仍未完成。

这会让“Agent 变强了没有”只能靠个案判断，无法像大厂一样用评测驱动发布。

### F. 跨平台隔离与交付链

Linux 的 bwrap 可用，Windows 只有 Job Object、macOS 是 sandbox-exec 的收敛版；浏览器凭据隔离、提示注入防护、供应链扫描仍浅。安装/更新有 SHA256，但没有 Windows Authenticode、macOS 公证，也没有团队共享空间。单用户自托管够用，企业交付不够。

## 3. 优先级

| 优先级 | 模块 | 为什么现在做 | 不做什么 |
|---|---|---|---|
| **P0** | Agent Teams v1（1.5.35 已落地；1.5.36 补账本 HTTP/工作台） | 直接补大厂最显眼的“多 Agent”差距；可复用 `task`、declared agents、subtask 事件 | 不做可视化 Team Canvas，不做无边界自治 |
| **P1** | 真实评测/轨迹回放 | 没有它，Teams 和长任务都无法证明变强 | 不追求公开榜单，不把 Mock 矩阵当模型能力 |
| **P1** | 远程 worker / 持久执行 | Autopilot 已有状态机，接 worker 协议即可跨机器恢复 | 不做多租户云平台，不做账号体系 |
| **P2** | MCP OAuth/治理 | 工具生态从“能接”到“敢给别人用” | 不做公共市场审核团队 |
| **P2** | 程序性记忆/上下文面板 | 提升长期使用体验，但不阻塞主路径 | 不训练自己的 embedding |
| **P3** | 签名/公证/团队空间 | 分发与企业采购需要，当前单用户不阻塞 | 不为签名重做安装器 |

## 4. 建议的下一块：Agent Teams v1

**已落地（1.5.35）**，实现记录见 `docs/mvp/AGENT-TEAMS-V1-2026-12-11.md`。实际范围与最初建议的差异：

1. 团队定义：先用 `team` 工具参数（`goal`、`mode`、`shared_context`、`members[]`），成员来自 `.claude/agents`；`.spark/teams/*.yaml` 清单留到 v2。
2. 执行协议：主 Agent 是 lead；`parallel` 成员各拿自己的 brief，`sequential` 把前一名摘要交给下一名。没有实时成员消息。
3. 共享产物：`.spark/teams/<team_id>.json` 由父进程原子写入，记录 goal、brief、每名成员摘要与错误；它是审计账本，不是实时共享黑板。
4. 边界：团队最多 4 人、深度 1（成员不能再派生 team）、预算/模型/工具白名单继承父会话和声明文件；团队级独立预算留到 v2。
5. 观测：`team_start/team_end` + 带 `team_id` 的 `subtask_*`；Web 端复用子代理卡，按成员展示摘要。
6. 验收：先完成协议级测试与并行/顺序真实工具路径；3 个真实仓库任务（前后端拆分、测试补齐、跨模块重构）的 pass@1、人工介入、token、失败恢复，作为下一轮评测闭环的输入，不能拿 mock 测试冒充。
7. 1.5.36 补齐只读账本查看：`GET /api/teams[?id=]` 投影 `.spark/teams/*.json`，工作台新增“团队”页；实现见 `docs/mvp/AGENT-TEAMS-LEDGER-2026-12-11.md`。
8. 1.5.37 把真实长任务报告聚合成 `GET /api/evals` 分数卡，并在工作台“证据”页接入评测卡与 turn 级轨迹回放；实现见 `docs/mvp/EVAL-EVIDENCE-2026-12-11.md`。团队矩阵与发布门禁仍待下一块；1.5.38 已完成 sequential 3 任务真实试点（pass@1 3/3），parallel/多模型仍未跑。

## 5. 结论

**没做的不是“Agent 主循环”，而是主循环外面的三层产品化：团队协作、真实评测、远程持久化。** 先做 Teams v1，再做评测闭环，最后接远程 worker；MCP 治理和签名分发放在后面。这样每一步都能用已有 loop/autopilot 验收，不需要重写内核。
