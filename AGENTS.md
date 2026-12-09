# AGENTS.md — Spark 项目指令

> 本文件是仓库级常驻指令。冲突时优先级：用户本轮明确指令 > 本文件 > `docs/architecture/` > 历史评审文档。
> 历史 `docs/reviews/` 保留原文，不代表当前状态。

## 角色

你在这个仓库里做两件事之一：执行 `docs/refactor/tasks/` 的任务卡，或按用户当轮要求做局部修改。不要自行扩大范围，不要先做大爆炸重写。

## 当前环境

- 仓库根目录就是工作目录；所有命令在仓库根目录执行，不再依赖 `/root/spark-dev` 或 `/root/spark-src`。
- **生产已上线：`https://spark.badhope.top/`。** 发布只走宿主机 `/_ops` 网关（见 `docs/DEPLOY_OPS.md`），不要直接 SSH 进容器改代码或重启 `spark`。
- 服务器和密钥不属于本仓库；不要读取、写入、打印或提交任何密钥。
- 当前可用环境：Python 3.11+、Node 22、Go 1.23。Rust 工具链尚未安装；`crates/` 已有代码主干，但本机不能跑 `cargo test`，不要声称已验证。

## 命令

```bash
# Python
python -m pytest -q
python -m ruff check src/spark tests scripts
python -m mypy src/spark --ignore-missing-imports

# Web
cd web && npm run build        # check:i18n + tsc + vite
cd web && npm run lint

# Go 边缘（CI 已跑；未进生产）
cd services/gateway && go test ./...
```

## 硬约束

- **行为不变优先于结构好看。** 拆文件前先冻结接口；每一步必须可运行、可回滚。
- 单文件目标 ≤600 行；超过 600 行的文件登记在 `docs/refactor/QUEUE.md`，由 `scripts/check_file_sizes.py` 守住，只减不增。
- **不重复造轮子。** HTTP/SSE、表单、弹窗、命令面板、i18n、图标、数据库迁移、代码生成等优先使用成熟开源库；只有 Agent 语义、工具策略、沙箱规则这些产品核心保留手写。
- **依赖许可证必须是可商用的宽松/弱 copyleft 许可。** 不允许 GPL/AGPL 或许可证不明的库进入默认安装或商业发行物；例外必须写 ADR 并得到用户确认。
- **项目自身协议是 PolyForm Noncommercial 1.0.0，商用需单独授权。** 不要把它改回 MIT，也不要在文档里写“开源许可证”。
- **不删除核心测试。** 可以删除已移除表面的测试、重复测试和一次性脚本；不许为了“好看”清空 `tests/` 或放宽断言。
- 前端文案必须同时补 `zh` 与 `en`；新组件优先复用现有设计系统，不再手写第三套图标/弹窗/表单。
- 不新增运行时依赖，除非先写 ADR 并说明许可证、体积、维护成本和替代方案。
- 不加宽沙箱，不改 `approval` 默认值，不改 `sandbox_mode` 默认值。
- 不硬编码密钥；不把密钥写进配置、日志、提交。
- 不再恢复 VS Code 扩展；IDE 入口只保留标准 ACP（Zed / JetBrains / Neovim）。
- 不再恢复 GitHub 自动部署/自动合并/镜像/PR 机器人。需要验证时在本地跑命令，不恢复自动流水线。

## Git

- Conventional Commits；一次提交一个逻辑变更；正文写“为什么”。
- 只推三个平台：GitHub `badhope`、Gitee、GitCode；禁止 `x33834`、`Morningstar202604`。
- 不 force push `main`；不推 `main`，除非用户明确要求。
- 不要提交 `node_modules/`、`__pycache__/`、`.pytest_cache/`、构建产物缓存或任何密钥。

## 架构入口

- 分层与积木顺序：`docs/architecture/LAYERS.md`
- 文件到层映射：`docs/architecture/MODULE_MAP.md`
- 语言迁移判据：`docs/architecture/LANGUAGE_MATRIX.md`
- 重建顺序与验收门：`docs/rebuild/BUILD_ORDER.md`
- 许可证矩阵：`docs/legal/THIRD_PARTY_LICENSES.md`

## 收尾格式

```text
任务：<名称>
状态：完成 / 未完成（原因）
改动：<文件与关键点>
验证：<命令 → 结果>
证据：<文档或测试路径>
提交：<commit hash>
遗留：<需要用户决定的点；没有写“无”>
```
