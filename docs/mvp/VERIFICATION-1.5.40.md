# 1.5.40 验收记录

主题：记忆作用域/保留期、团队子调用安全重试、MCP 配额与熔断。版本 `1.5.40`，基线 `1.5.39`（`4e93f35`）。

## 1. 本轮改动

| 层 | 改动 | 代码 |
| --- | --- | --- |
| 记忆 | 工作区作用域、global 迁移、保留期、检索隔离、Web 管理 | `memory/store.py`、`memory/service.py`、`MemorySettings.tsx`、`memoryApi.ts` |
| 运行时 | 团队子调用未执行工具才重试；provider 缺模型降级父模型；账本与 UI 标记 | `core/subagent_runner.py`、`core/team_runner.py`、`models.py`、`ToolBlock.tsx` |
| 工具 | MCP 每分钟配额、连续失败熔断、冷却、运行时统计、设置页字段 | `tools/mcp_bridge.py`、`platform/config/models.py`、`SettingsModal.tsx` |
| 文档 | STATUS/FEATURES/竞品对比去 stale；审计与 HARD-TODO 标注补丁边界 | `docs/` |

## 2. 测试

- 新增功能：`tests/test_memory.py` + `tests/test_memory_scope.py` + `tests/test_team_retry.py` + `tests/test_mcp_governance.py` → **22 passed**。
- MCP/配置回归：`test_mcp.py`、`test_mcp_settings_restore.py`、`test_mcp_bridge_boundary.py`、`test_mcp_audit.py`、`test_mcp_metrics.py`、`test_settings_roundtrip.py`、`test_config_provenance.py` → **49 passed**。
- 桥接兼容与 SSE 契约：`test_sse_contract.py` + `test_web_security_hardening.py` → **46 passed**。
- 前端：`npm run build` 通过；i18n **1125 keys / 1055 `t()`**；入口 `index-Bu26_K63.js`（444.01 kB，gzip 128.87 kB）。

## 3. 全量

- `PYTHONPATH=src python -m pytest -q` → **2324 passed, 17 skipped, 3 warnings，809.22s**。
- 首轮全量暴露 9 个真实回归：`full_config` 对轻量 bridge 测试替身直接调用 `runtime_snapshot`（3 项安全硬化 + 1 项 MCP 设置）、`subtask_retry` 未声明到前端 `ChatEvent`（1 项 SSE 契约）、版本徽标/CHANGELOG/验收记录未收口（2 项），以及连带失败的 2 项 MCP 设置。全部按根因修复后复跑全绿。
- `ruff check` 对全部改动 Python 文件通过；`git diff --check` 通过。
- 前端 `npm run build` 通过：i18n **1125 keys / 1055 `t()`**，入口 `assets/index-Bu26_K63.js`（444.01 kB，gzip 128.87 kB）。

## 4. 生产

- 部署：`scripts/deploy-ops.sh` 成功，Ops 作业 `1797019674367`，时间戳 `20261212-040753`。
- 容器内登录后 `/api/status`：`version=1.5.40`、`model=Agents-A1`、`workdir=/workspace`。
- `/api/memory?scope=current+global`：`current_scope=workspace:workspace:c52ddf6553`、`global_scope=global`，返回全局旧记忆且带 `scope` 字段；旧记录默认 `global` 的迁移路径在真实生产库生效。
- `/api/config`：`mcp_status=[]`（生产当前未配置 MCP server），`mcp_boot.samples=0`；设置页新增的配额/熔断字段已由 `mcp_status.runtime` 接口承接。为验证渲染，在生产设置页临时展开一行未保存的 MCP server，看到“每分钟调用上限 120 / 连续失败熔断 5 / 熔断冷却 30 秒”，未点保存、未改生产配置。
- 截图：
  - `spark-memory-1.5.40.png`：长期记忆保留期 180 天。
  - `spark-memory-entries-1.5.40.png`：记忆条目管理，显示当前作用域 `workspace:workspace:c52ddf6553`、全局条目与添加/删除入口。
  - `spark-mcp-1.5.40.png`：MCP 治理字段。

## 5. 边界

- 团队矩阵仍为 7/8；本次重试逻辑尚未用真实 provider 重跑矩阵。
- MCP OAuth、远程 MCP 网关、程序性记忆、远程 worker、跨平台签名、原生 IDE 真实 GUI、多人协作仍未完成，继续留在 `docs/roadmap/HARD-TODO/`。
