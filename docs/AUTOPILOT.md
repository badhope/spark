# Autopilot：端到端无人值守编程

> 定位：把“需求→计划→编码→独立测试→失败回灌→复核”做成一个可恢复、可熔断、可审计的运行器。
> 入口：`spark autopilot "你的编程需求" --workdir .`
> 代码：`src/spark/autopilot.py`；提示词：`src/spark/prompts/autopilot_*.md`；测试：`tests/test_autopilot.py`、`tests/test_cli_autopilot.py`。

## 1. 它是什么

Autopilot 不是第二个 Agent Loop。每一轮仍由现有的 `AgentLoop` 执行，复用审批、沙箱、工具校验、检查点与模型路由。Autopilot 只负责四件事：

1. **状态机**：build → repair → audit → done；
2. **独立验证**：测试由运行器自己跑，不采信模型“已完成”的自述；
3. **失败回灌**：把测试输出、错误输出原样塞回下一轮；
4. **熔断与恢复**：超时、成本、最大轮次、连续无进展、连续模型错误都能停；状态每轮落盘。

## 2. 快速开始

```bash
# 首次运行（默认 full-auto + workspace 沙箱 + 无网络）
spark autopilot "为 auth 模块补一个请求频率限制，并加回归测试" --workdir .

# 限制成本与轮次
spark autopilot "修复 issue #42 的空指针" --workdir . \
  --max-turns 6 --turn-timeout 600 --task-timeout 2400 --max-cost-usd 2.0

# 进程中断后继续（状态文件保留会话、轮次与未完成轮次标记）
spark autopilot --resume .spark/autopilot/<run-id>.json --workdir .

# 长轮次心跳（默认 30 秒；只更新状态文件 mtime，不并发重写 JSON）
spark autopilot "重构 parser" --workdir . --heartbeat-interval 15

# 机器可读事件（NDJSON，适合 CI/队列）
spark autopilot "重构 parser" --workdir . --json

# 入队无人值守任务（队列 worker 由 spark web 提供）
spark queue add "为 parser 加一个边界测试" --kind autopilot --workdir . --max-turns 6
spark queue list
```

> `spark queue add` 只负责入队；真正的队列 worker 在 `spark web` 进程里。没有运行中的 Web 服务时，任务会留在 `queued`，不会被偷偷执行。

退出码：`0` = passed；`1` = failed/blocked；`2` = 参数/安全边界错误。

## 3. 状态机

```
build ──测试失败──> repair ──测试通过──> audit ──测试通过──> done
  │                    ↑                    │
  └────测试通过────────┘                    └──测试失败──> repair
```

- **build**：读仓库、判断场景、给计划、开始实现；不是只输出方案。
- **repair**：把独立测试的失败输出、上一轮摘要、当前 diff 回灌；要求修根因、不跳测试。
- **audit**：测试已绿后做一次需求覆盖复核；只补缺口，不扩范围。
- **done**：独立测试通过 + 有真实代码变更 + 复核完成。

## 4. 队列执行

队列行有两种类型：`agent`（普通提示词）和 `autopilot`（无人值守编程任务）。Autopilot 行复用同一套任务队列：

```bash
# CLI 入队；--workdir 必须与 Web 服务的工作目录一致
spark queue add "修复登录过期判断并补回归测试" \
  --kind autopilot --workdir . --max-turns 6 --max-cost-usd 1.5

# 查看、暂停、恢复
spark queue list
spark queue pause
spark queue resume
```

Web 设置 → 系统 → 任务队列也可以选择 `Autopilot` 类型入队。

行为：

- **排队**：只在没有非队列会话忙碌时领取；`queue_workers` 可开 1–4 个 worker；
- **重试**：失败行按 `max_attempts` 重试；第二次及以后会把上一次失败账本归档为 `queue-<id>.attempt<N>.json`，再开新账本，避免在已失败的旧状态上空转；
- **配额**：任务数日配额 `agent.queue_daily_limit` 与成本日上限 `agent.queue_daily_cost_usd` 在领取前生效；
- **暂停/恢复**：跨进程重启保留；
- **崩溃恢复**：进程死在轮次中时，下一次 `--resume` 读取同一账本，重试中断轮；
- **账本位置**：默认 `.spark/autopilot/queue-<task-id>.json`；`.spark` 不进入 diff 指纹。

## 5. 提示词体系

| 文件 | 用途 |
|---|---|
| `prompts/autopilot_contract.md` | 总契约：先读后改、最小 diff、验证独立、失败回灌、安全边界、场景矩阵 |
| `prompts/autopilot_build.md` | 首轮：仓库理解 → 场景判断 → 计划 → 实现 → 目标测试 |
| `prompts/autopilot_repair.md` | 修复轮：根因分类 → 读失败链路 → 最小修复 → 回归测试 |
| `prompts/autopilot_verify.md` | 复核轮：需求覆盖、边界、权限、回滚、最终测试 |

场景矩阵覆盖：新功能、Bug 修复、重构、测试补强、性能、安全、文档/配置、环境/依赖。矩阵是**入口分类**，不是“100% 场景覆盖”的证明；真实覆盖率由仓库任务基准与压力矩阵分别度量。

## 6. 可靠性边界

| 机制 | 行为 |
|---|---|
| 单轮超时 | `--turn-timeout` 交给 `iter_turn_sync`；超时记为该轮失败，下一轮可继续 |
| 任务总时限 | `--task-timeout` 到点即停，不无限跑 |
| 最大轮次 | `--max-turns` 硬上限，50 封顶 |
| 成本上限 | `--max-cost-usd` 或 `config.agent.max_session_cost_usd`；按轮累计 |
| 连续模型错误 | 默认 2 次后 failed；同一轮内遇到全模型 5xx/503 先按 `--provider-retry-limit` 退避重试，不占用轮次和连续错误预算 |
| 连续无进展 | 默认 2 轮：diff 指纹 + 测试输出指纹 + 工具调用指纹（名称/参数摘要）三路同时不变才停 |
| 无代码变更 | 测试通过但 diff 为空 → failed，不把“没改代码”当交付 |
| 崩溃恢复 | 每轮开始前先落盘 `turn_in_progress` / `active_prompt` / `pid`；`--resume` 检测到未完成轮次时标记为中断、保留原提示词重试该轮，不跳过；审计轮中断会强制重审 |
| 模型整体 5xx | 默认 3 次退避：30s / 60s / 120s，任务总时限内生效；`--provider-retry-limit 0` 可关闭 |
| 心跳 | 长轮次每 `--heartbeat-interval` 秒更新状态文件 mtime；只触碰时间戳，不并发重写 JSON 账本 |
| 沙箱 | 默认 `workspace`；`unrestricted` 必须显式 `--allow-unrestricted` |
| 网络 | 默认关闭；`--network` 才放开工具网络 |
| 审批 | 只允许 `full-auto`；需要人工审批请用 `spark exec` / `spark web` |
| 运行输出 | `--json` / 日志请写到工作区外；写进工作区会进入差分指纹，造成假变更并干扰模型 |
| 队列接入 | `kind=autopilot` 行由 `spark web` 的队列 worker 执行；暂停、日配额、成本上限与崩溃恢复复用同一队列 |
| 队列重试 | 终态失败按队列 `max_attempts` 重试；新尝试归档旧账本，不在失败状态上空转 |

## 7. 已验证 / 未验证

已验证（本轮）：

- 26 项 `tests/test_autopilot.py` 单元测试；其中包含全模型 503 退避重试、非 provider 错误不重试、重试上限、裸 503 不误重试，以及“轮次开始前写入 turn_in_progress”的崩溃标记测试、`prepare_resume` 重试未完成审计、工具调用参数指纹、三路指纹无进展判定，以及 POSIX 子进程在轮次中被真实 `SIGKILL` 后恢复并 passed 的测试；
- 4 项 `tests/test_cli_autopilot.py` CLI 边界测试；
- 1 项 `tests/test_autopilot_e2e.py`：真实 `AgentLoop` + `write_file` + 真实 `pytest` + 独立 verifier，完成 build/audit 并 passed；
- 1 项 `tests/test_cli_autopilot_kill9.py`：真实 `spark autopilot` 子进程 + 真实 `AgentLoop`，在轮次中 `SIGKILL`（POSIX `kill -9`），再用 `--resume` 续跑并 passed；验证 `turn_in_progress` 落盘、恢复计数、基线 diff 不误判；
- 1 项 `tests/test_queue_autopilot.py`：队列行 `kind=autopilot` 走真实 `AutopilotRunner` + `AgentLoop` + `pytest`，记录 delivery；终态失败重试会归档旧账本；
- `tests/test_task_queue.py` 新增 kind/options 往返与非法 kind 拒绝；
- 2 次真实本地模型验收：MiniCPM5-2B + 真实独立仓库 + 真实 pytest。第一轮 4 轮、11 次工具调用；最终代码干净仓库重跑 4 轮、8 次工具调用；均为 build→repair(2)→audit 后 passed。记录 `docs/reviews/2026-11-24-autopilot-local-model.md`，原始 NDJSON `...-local-model.ndjson` 与 `...-local-model-rerun.ndjson`；
- 120 例合成压力矩阵：10 类场景 × 12 组边界，全部通过（见 `docs/reviews/2026-11-24-autopilot-stress.json`）；
- 非 Git 工作区文件指纹、Git 工作区 status/diff 指纹；
- 无变更、无进展、超时、成本、连续错误、恢复等失败路径。

已验证与仍未覆盖（如实标注）：

- **真实模型 + 独立仓库的长任务验收**：2026-12-11 已完成 3 个独立仓库的 `Agents-A1` 基准，22/28/30 次工具调用、5/5/6 个文件、pass@1 3/3，测试文件零改动；详见 `docs/mvp/LONG-TASK-2026-12-11.md`。`AUT-05` 主验收线关闭。
- **第三方开源仓库 + 依赖安装**：2026-12-11 在 `python-dotenv` 上游仓库上通过。`qwen3.8-max` 3 轮、98 次工具调用、4 个源文件，独立 `python -m pytest -q` 为 295 passed / 1 skipped，`report.json` 的 `passed=true`。此前 `Agents-A1` 配额耗尽、`deepseek-v4-pro`/`glm-5.4`/`minimax-m4` 首轮收束不足；证据见 `docs/mvp/THIRDPARTY-BENCH-2026-12-11.md`。1.5.33 修复了基准中暴露的 `grep(path=文件)` 永远返回 `no matches` 的工具缺陷。
- **多模型同任务矩阵**：2026-12-11 在同一个 5 模块 `shop5` 夹具上跑 `qwen3.8-max`、`deepseek-v4-pro`、`minimax-m4`：前者 2 轮 / 27 次工具调用 / 127.6s / 29 passed；中者 2 轮 / 49 次 / 498.5s / 29 passed；后者 turn 1 300s 超时、turn 2 上游 503 未完成。详见 `docs/mvp/AUTOPILOT-RUN-VIEW-2026-12-11.md`。
- **100% 场景覆盖**：合成矩阵只覆盖运行器可枚举的失败模式，不等于编程场景全覆盖；第三方开源仓库、依赖安装、复杂 CI 仍是扩展项。
- **真实模型 + 独立仓库的 `kill -9` 长跑验收**：2026-12-11 已在 `shop-refactor` 第 1 轮真实模型请求中 `kill -9`，`--resume` 后 passed，`recovered_interruptions=1`，18 次工具调用、5 个文件、测试文件未改。真实工具可能已部分落盘，恢复时靠独立 verifier 重新判断，不承诺回滚半成品。
- **上游模型整体 503**：1.5.31 起同一轮内默认退避重试 3 次（30/60/120s），覆盖短暂网关抖动；若上游持续不可用，仍会按连续错误预算失败，运行器只能保留现场并恢复，不能凭空完成推理。

## 8. 下一步

1. ✅ 接入 `task_queue`：`kind=autopilot` 行可排队、重试、配额；
2. ✅ 建 3 个独立仓库、20+ 工具调用真实基准，记录 pass@1、耗时、token 与恢复；第三方开源仓库/依赖安装仍待扩展；
3. ✅ 在临时仓库做真实 CLI + AgentLoop `kill -9` 恢复测试；
4. 🟡 `--max-cost-usd` 与 provider 成本台账对账：基准报告已把 `tokens.cost_usd`、`priced_calls`、`cost_source`、`budget_ok` 写入 `report.json`；未收录模型明确标 `unpriced`，不再把 `0.0` 当成真实成本。端点未返回账单金额，真实扣费对账仍待 provider 侧数据；
5. 🟡 队列与类型入口已加；独立运行视图已落地：`GET /api/autopilot` 只读投影 `.spark/autopilot/*.json`，右侧工作台“自动”页展示阶段、轮次、测试门、成本与进程在线，展开可看需求、测试输出和最近 20 条轮次。停止/恢复仍走队列入口，尚未并入该视图。
