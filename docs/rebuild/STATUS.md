# 当前状态（2026-12-03）

## 1. 已完成

| 项 | 结果 | 证据 |
|---|---|---|
| 服务器下线 | Spark 的 `spark-web` / `spark-web-dev` / `spark-token.timer` 已 inactive/disabled；8080/5173/8088 已释放；Nginx 只留 `xingji` | 不重新部署；交接私钥按用户要求保留 |
| VSCode 扩展 | 整个 `vscode-spark/`、`scripts/verify_vscode.py`、版本锁测试删除 | commit `4cfa13f` |
| 死前端 | `MobileShell.tsx`、`BrowserModal.tsx`、`FileViewer.tsx`、`api/schema.ts`、Orval/OpenAPI 快照删除 | commit `4cfa13f` |
| GitHub 自动化 | 全部 `.github/workflows/*` 与 `dependabot.yml` 删除 | commit `4cfa13f` |
| 许可证 | MIT → PolyForm Noncommercial 1.0.0；新增商业授权说明与第三方许可证清单 | commit `d37caa3` |
| GPL 依赖 | `extract-msg` 从默认 `office` extra、代码路径、测试、spec、lock 移除 | commit `d37caa3` |
| Go 网关 | `spike/gateway` → `services/gateway`；`go test ./...` 通过 | commit `d2ee830` |
| 分层文档 | L0-L9、逐模块映射、语言矩阵、积木重建顺序、严格评审 | commit `c51599c` |
| 前端构建 | 312 包安装；i18n 1,144 key / 943 `t()` 通过；主包 390.22KB / gzip 117.11KB | 本地构建 |

## 2. 没有做、也不假装做

- **没有部署**。服务器已下线，不存在“线上验证通过”。
- **没有切 nginx**。Go 网关只是代码候选；没有 `X-Spark-Token` 透传验证前不能切。
- **没有写 Rust**。当前无 `cargo`、无 `Cargo.toml`、Rust 0 行；先装工具链、先做影子对比，不能把计划写成已迁移。
- **没有硬拆巨型文件**。`SettingsModal.tsx` 2,649 行、`cli.py` 3,905 行、`store.py` 1,952 行、`web/` 11,473 行，先冻结契约再拆；按行数硬切只会把耦合搬进更多文件。
- **没有恢复自动部署/自动合并/镜像**。

## 3. 保留的边界

- **核心测试保留**：删的是 VSCode/旧表面测试与发布流水线，不是核心回归测试；重构不能拆安全带。
- **产品内置定时任务保留**：它是产品功能，不是 GitHub/发布自动化。若要把产品功能一起删，需要单独确认。
- **桌面壳保留为可选**：`pywebview[qt]` 会拉 PyQt6（GPL），不进入默认商业发行物；商业发行前必须替换或取得 Qt 商业授权。

## 4. 语言结论

| 部分 | 结论 |
|---|---|
| Agent 内核 / Provider / 工具语义 / 提示词 / CLI/TUI | **Python 保留** |
| HTTP 边缘 / SSE / 鉴权 / 限流 / 静态 | **Go**，先在 `services/gateway` 做影子 |
| 会话 / 队列 / 租约 / 设备 / 配额 / 审计 | **Go + Postgres**，第二阶段 |
| PTY / 沙箱执行 / diff / 原子写 | **Rust 候选**，先工具链与等价测试 |
| 代码索引 / 符号图 | **Rust 候选**，先 profile，不能凭感觉 |
| 前端 | **TypeScript 保留**，换成熟组件库/表单/i18n，不换框架 |
| 数据库 | 本地 SQLite、平台 Postgres；统一 SQLAlchemy/Alembic，不手写迁移 |

迁移判据：p95/内存/并发/安全边界至少一项 ≥30%，且有一键回退；否则留 Python。

## 5. 下一步（L0）

1. 建 `src/spark/domain/`：Session、Turn、Message、Approval、ToolCall、Checkpoint、Lease、Device、Tenant。
2. 建 `src/spark/ports/`：`LLM`、`Tool`、`Storage`、`ExecSandbox`、`EventSink`、`IndexService`，每个带 fake 与契约测试。
3. 建 `contracts/`：HTTP/SSE 事件、工具参数 JSON Schema、错误码；前端类型由契约生成。
4. 冻结后再做 L1 配置拆分与 L2 Repository，不先动 UI/Agent 行为。

## 6. 关键文件

- `docs/architecture/LAYERS.md` — L0-L9 分层
- `docs/architecture/MODULE_MAP.md` — 逐模块落点
- `docs/architecture/LANGUAGE_MATRIX.md` — 迁移判据
- `docs/architecture/STRICT_REVIEW.md` — 严格质疑
- `docs/rebuild/BUILD_ORDER.md` — 积木顺序
- `docs/legal/THIRD_PARTY_LICENSES.md` — 依赖许可证
