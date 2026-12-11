# 1.5.41 验收记录

主题：程序性记忆 v1。版本 `1.5.41`，基线 `1.5.40`（`d348296`）。

## 1. 本轮改动

| 层 | 改动 | 代码 |
| --- | --- | --- |
| 记忆 | 从“回合成功 + 工具全部成功 + 有写操作 + 有显式测试/检查”的回合提炼 `触发 → 步骤 → 验证 → 证据` 流程卡；按工作区隔离、按触发去重、最多 5 步/400 字符 | `src/spark/memory/service.py` |
| 配置 | `MemoryConfig.procedure_enabled`（默认 true）；配置写入、状态回显与设置 API 全链路 | `platform/config/models.py`、`writer.py`、`web/state_parts/status.py`、`web/_handlers_settings.py` |
| 聊天接入 | 收集结构化 `tool_trace`（工具名/参数/成功失败）与 `turn_ok`，真实回合传给记忆服务 | `src/spark/web/_handlers_chat.py` |
| Web | 设置页“程序性记忆”开关、记忆类型“流程卡”、条目删除；中英文文案 | `MemorySettings.tsx`、`SettingsModal.tsx`、`types.ts`、`i18nMemory.ts` |
| 检索 | 流程卡优先注入最多 2 条，再补其他记忆；关闭开关后不捕获也不注入 | `src/spark/memory/service.py` |

## 2. 定向测试

- 新增 `tests/test_procedural_memory.py` → **9 passed**：成功回合生成、`record_turn` 接入、失败/未验证/只读+测试跳过、同触发去重、工作区隔离与检索注入、动作/验证判定、开关关闭、自动抽取关闭时仍可单独捕获、TOML 持久化。
- 记忆/作用域/设置/配置/MCP 回归 → **39 passed**。
- 聊天 SSE 契约 + 版本一致性 → **21 passed**（版本一致性暴露 README 指向不存在的 1.5.41 验收记录，已补本文件后复跑）。
- 前端 `npm run build` 通过：i18n **1128 keys / 1059 `t()`**；入口 `assets/index-rRY-9Xxu.js`（444.53 kB，gzip 129.10 kB）。

## 3. 全量

- `PYTHONPATH=src python -m pytest -q` → **2333 passed, 17 skipped, 3 warnings，970.03s**。
- 第一次全量在满载下 `test_send_message_and_tool_call` 的 20s UI smoke 等待超时（2329 passed / 1 failed）；单独复跑通过，确认不是功能回归。把该 smoke 的等待放宽到 30s 后，最终全量全绿。
- `ruff check` 对改动 Python 文件通过；`git diff --check` 通过。

## 4. 生产

- 部署：`scripts/deploy-ops.sh` 成功，Ops 作业 `1797025352735`，时间戳 `20261212-054231`。
- 容器内登录后 `/api/status`：`version=1.5.41`、`model=Agents-A1`、`workdir=/workspace`。
- `/api/config` 的 `memory`：`enabled=True`、`auto_extract=True`、`procedure_enabled=True`、`retention_days=180`。
- `/api/memory` 实测可新增 `type=procedure` 条目，返回 `scope=workspace:workspace:c52ddf6553`，列表回读 `type=procedure`，删除后不再出现；临时条目已清理，生产库回到 18 条（9 preference / 7 project / 2 lesson）。
- 代码托管：Gitee / GitCode `main` 已同步到 `05a551e`；GitHub `main` 仍为 `d348296`。当前环境可用的 GitHub 令牌属主为 `Morningstar202604` / `X33834`，对 `badhope/spark` 只有读权限；`badhope` PAT 已失效。没有把“三端同步”写成已完成，需补一枚有 `badhope/spark` 写权限的 PAT 后重推。
- 设置页截图：
  - `spark-procedure-1.5.41.png`：长期记忆页新增“程序性记忆”开关及说明。
  - `spark-procedure-list-1.5.41.png`：记忆条目区显示“流程卡”类型、临时流程卡样例与删除入口；截图后临时条目已通过 API 删除。

## 5. 边界

- 本版只固化“显式验证通过”的流程，不把没有测试/检查的回合写成规则；只作建议注入，不自动执行。
- 程序性记忆的准确率评测集（至少 30 条含反例）、人工审核/回滚、错误流程一键废弃仍未完成，继续留在 `docs/roadmap/HARD-TODO/05-procedural-memory.md`，不按大厂级完整能力计。
