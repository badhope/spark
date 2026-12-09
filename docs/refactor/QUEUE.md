# 任务队列与状态

> 每完成一项就改这里；状态有五种：`未开始` / `进行中` / `待验收` / `已完成` / `已冻结`。
> “证据”一栏填任务卡末尾实际贴的命令输出位置或摘要，不要写“已测试”。

| 波次 | 任务 | 状态 | 负责人 | 开始 | 完成 | 证据 |
|---|---|---|---|---|---|---|
| W0 | 基线、可回滚、黄金会话 | 已完成 | — | 2026-12-02 | 2026-12-03 | 审计基线 `8bc281b`；前端构建通过；Go `services/gateway` 12 tests |
| W1 | 拆 6 个巨型文件 + 5 个环 | 已完成 | — | 2026-12-02 | 2026-12-04 | 6 文件 4006/1992/1872/2201/1391/1330 → 465/44/48/161/316/207，全部 ≤600；AST+Tarjan 277 模块 SCC>1=0；lint-imports 9 kept/0 broken；全量 2054 passed, 16 skipped；证据见 `docs/refactor/tasks/W1-拆文件.md` |
| W2 | domain/ports/app 骨架 | 已完成（app 层已退役） | — | 2026-12-03 | 2026-12-04 | AgentRuntime + 5 app 服务；fake 8 passed，golden 20/20，domain/app 覆盖率 94.66%；3 条 W2 契约 KEPT；证据见 `docs/refactor/tasks/W2-骨架.md`。2026-12-09：生产控制流已统一到 `core/graph`，`spark.app.agent` 不再存在；剩余 5 个 app 服务无生产调用，已删除，`domain` / `ports` 保留 |
| W3 | 物理迁移 + 插件 SDK + 架构图 | 已完成 | — | 2026-12-04 | 2026-12-04 | config→platform/config、browser→adapters/browser，旧路径保留 ≤6 行壳；plugin_api + 示例 + PLUGIN_SDK；arch_map + CODEOWNERS；全量 2057 passed；证据见 `docs/refactor/tasks/W3-迁移.md` |
| W4 | Go 边缘 | 已冻结（代码保留，未进生产） | — | 2026-12-02 | 2026-12-09 | `services/gateway` 14 tests；20 条 golden 经网关 0 帧差异；1,000 并发回放 0 失败；未做 nginx 灰度与 7 天观察，生产仍由 Caddy + Python 边缘承载 |
| W5 | 企业控制面 + Postgres | 已冻结（enterprise 可选面） | — | 2026-12-04 | 2026-12-09 | Python 控制面 + Postgres：AgentSession/Quota/Lease API、镜像/对账、双租户 50 会话、429、租约接管；72h/7d 观察与 worker 队列接入未完成 |
| W6 | Rust 执行原语 | 已冻结（实验代码，默认未启用） | — | 2026-12-04 | 2026-12-09 | `spark-exec`（PTY/原子写/diff/Landlock+seccomp/JSON-RPC）+ `spark-index`（6 语言 + SHA 增量缓存）；2026-12-04 记录 `cargo test --workspace` 13 passed；当前开发机无 cargo，未复验；默认 `exec_backend=python` |

> 文件体量门禁：`scripts/file-size-baseline.json` 记录 41 个存量超限文件；新增超限直接失败，存量只能缩小，不能继续增长。

## 途中发现（不在当前任务卡范围内的问题，先记不修）

| 日期 | 发现 | 影响 | 建议归入 |
|---|---|---|---|
| 2026-12-02 | `/opt/spark/venv` 缺 pytest/ruff 等开发工具，部署门禁跑不起来 | 高 | 已在 W0 前修复 |
| 2026-12-02 | 线上 `spark-web` 单实例，重启即断流 | 中 | W5 |
| 2026-12-02 | `web` 与 `control` 两套数据模型并存 | 高 | W5 |
| 2026-12-04 | 构建 VM 已补装 PostgreSQL 14 与 Rust 1.75；W5 只完成 Postgres 基础，W6 尚未建 crate | 高 | W5/W6 前置 |

## 节奏约定

- 生产已上线；发布只走宿主机 `/_ops` 网关，每块积木以本地契约测试和线上验收双层为准，不做大爆炸上线。
- 波次之间留 2 天缓冲，用来补测试和还债，不塞新功能。
- 连续两周没有关闭任何台账项，暂停新波次，先还债。
