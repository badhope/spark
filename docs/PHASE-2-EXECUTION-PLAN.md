# Phase 2「上下文与延迟」执行计划

> **2026-12-10 审计修订：** 本文的 token `-30%` 门禁保留为原始目标，但实际 `+75.1%` 对比未控制工具轮次，已撤回；TTFT 不能用非默认模型算默认配置通过。修正与新口径见 `docs/mvp/GATE-AUDIT-2026-12-10.md`。

> 制定日期：2026-12-10。依据 `docs/reviews/2026-11-23-competitive-strategy.md` 第 8 节，以及当前仓库实际能力重写。Phase 2 不新开产品线，所有能力接回 `semantic_index.py`、`providers/routing.py`、`core/loop.py`、`tools/goal.py` 与现有 Web 工作台。

## 0. 一句话目标

让 Agent 在**同一张任务台上**做到三件事：找得准（跨文件检索召回达标）、等得少（首 token 与本地小任务延迟达标）、花得少（同等任务 token 成本下降），并把 Goal 从“手动续跑”升级为“有证据的自动续跑”。

## 1. 当前起点（事实盘点）

| 能力 | 现状 | 差距 |
|---|---|---|
| 代码语义索引 | `semantic_index.py` 已有符号感知分块、增量索引、BM25+向量+符号重排，`INDEX_VERSION=2` | 没有 50 条人工标注查询集，`recall@10` 未测；查询改写、路径先验、跨语言符号扩展未系统化 |
| 模型路由 | `providers/routing.py` 支持 capability/cost/offline 选择；免费模型自动检测已上线 | 没有按任务类型的模型记分牌；路由结果不可解释、不可回放；无统一 TTFT 阶段遥测 |
| 缓存 | Anthropic 原生 prompt cache 已接；OpenAI-compatible 只回传 cached tokens | 没有跨 provider 的稳定前缀缓存策略；没有可复用的只读检索结果缓存 |
| Goal | `goal_auto_turns` 默认 2，同一条 SSE 内自动续跑；跨重启是“可见 + 一键续跑” | 没有后台自动续跑、没有按证据停止、没有跨重启自动恢复 |
| 延迟 | Phase 0 记录：qwen-flash 30 任务 TTFT p50 4.15s / p95 7.82s；本地 2B 小任务 90.9s | 云 TTFT p50 ≤2.5s、本地小任务 ≤60s 均未达标 |
| 成本 | 有成本台账；OpenAI-compatible 网关成本常为 null | 没有按任务的 token 成本基线，无法证明 -30% |

## 2. 目标与非目标

### 2.1 必须过的门

| 指标 | 口径 | 目标 |
|---|---|---|
| `recall@10` | 50 条人工标注查询，跨文件/跨语言/同义改写混合；命中定义文件或包含目标的 chunk 即算 | ≥80% |
| 云模型 TTFT p50 | 同一台 4 vCPU/8GB 云主机，真实流式请求，从 HTTP 提交到首个可见 delta；至少 30 次采样 | ≤2.5s |
| 云模型 TTFT p95 | 同一批采样 | ≤6s |
| 本地 2B 小任务 | 固定 10 个单文件/双文件小任务，MiniCPM5-2B Q4，端到端从提交到测试通过 | ≤60s |
| token 成本 | 同一批 10 个任务，Phase 1 基线 vs Phase 2，按 provider 公开价目或网关返回计 | -30% |
| Goal 自动续跑 | 目标未完成且上一轮有进展时自动下一轮；连续 2 轮无进展或超预算即停；每轮有测试/命令证据 | 10/10 用例通过，无死循环 |

### 2.2 明确不做

- 不做完整 IDE 替换，不碰 Tab 补全。
- 不把 2B 本地模型包装成主力模型；本地结果只用于“小任务/离线”场景。
- 不为追求 TTFT 伪造缓存命中；不能把“响应缓存”当成“模型变快”。
- 不引入第二套向量数据库或外部检索服务；继续用现有 sidecar 与索引。

## 3. 四条工作流

### P2-A 语义索引 v1：从“有索引”到“可证明找得准”

**交付**
1. `evals/context/queries.jsonl`：50 条查询，字段 `query`、`repo`、`expected_paths`、`expected_symbols`、`kind`（跨文件/同义/跨语言/长上下文）。查询从真实开发任务反写，不用代码注释自问自答。
2. `scripts/eval_recall.py`：对每个查询跑 `semantic_index.search()`，输出 `recall@1/5/10`、MRR、命中路径；支持 `--repo`、`--rebuild`、`--json`。
3. 索引增强：
   - 查询意图识别：符号名/文件路径/自然语言三类，分别调权。
   - 路径先验：同目录、同包、测试对应文件、近期修改文件加权，但不压过语义相关。
   - 符号扩展：命中符号后拉取其定义、直接调用者/被调用者的一跳上下文。
   - 混合融合：BM25、向量、符号三路用 RRF 融合，保留现有关闭开关。
4. 缓存与增量：查询 embedding 进程内 LRU；文件 SHA256 未变不重算；索引重建仍后台，不阻塞首轮 TTFT。

**验收**
- 50 条查询 `recall@10 ≥ 80%`；`recall@5` 作为观察指标，不硬压。
- 5,000 文件仓库重建 < 90s（4 vCPU）；增量更新 50 文件 < 5s。
- 现有 `tests/test_semantic_index.py`、`test_p0_repo_map.py` 零回归。

### P2-B 延迟遥测、模型路由与缓存

**交付**
1. TTFT 阶段遥测：在 `otel.py` 增加 `spark.llm.stage` span，阶段固定为 `submit`、`queue`、`context`、`provider`、`first_token`、`render`；每个阶段记录毫秒、模型、provider、是否缓存命中。Web 设置页只展示最近 20 次 p50/p95，不暴露 prompt 内容。
2. 模型记分牌：`evals/models/scoreboard.json` 记录每个模型在任务类型（修 bug/加功能/重构/检索/测试生成）上的 `pass@1`、TTFT p50/p95、每任务 token、人工干预次数；`providers/routing.py` 读取记分牌，路由时返回 `reason`（能力匹配/成本/延迟/离线）。
3. 路由策略：任务类型先用轻量分类（关键词 + 文件变更范围 + 是否跑测试），选择候选模型；候选按记分牌排序，保留现有 fallback。路由可关闭，关闭后回退当前默认模型。
4. 缓存：
   - 稳定前缀：系统提示、工具 schema、仓库地图等不变部分做前缀哈希；provider 支持 prompt cache 时透传 cache 标记；不支持时只记录可缓存 token 比例，不假装命中。
   - 检索缓存：同一仓库同一索引版本的 `search(query)` 结果缓存 10 分钟，文件变更使索引版本失效。
   - 不缓存写工具结果、审批结果、测试输出。

**验收**
- 30 次真实云请求 TTFT p50 ≤2.5s、p95 ≤6s；若单模型达不到，允许路由到更快模型，但必须给出记分牌理由。
- 路由 reason 在 API 与 UI 可见；关闭路由后行为与 Phase 1 一致。
- 现有 `tests/test_reasoning.py`、`test_prompt_cache.py`、`test_model_auto_select.py` 零回归。

### P2-C Goal 自动续跑与证据门

**交付**
1. `GoalRunner`：在 `core/loop.py` 的 goal 分支增加后台续跑循环；每轮结束读取 `goal_update` 证据，未完成且有进展则自动下一轮。
2. 停止条件：连续 2 轮无进展、达到 `goal_max_turns`、达到 token/成本预算、用户暂停/取消、审批拒绝。任一触发写 `goal_stopped` 事件并保留原因。
3. 跨重启：`goals` 表增加 `last_run_at`、`stop_reason`、`evidence_json`；Web 启动时显示“可续跑”横幅，后台不自动开跑，需用户点一次“继续”；之后按上述规则自动。
4. 证据：每轮至少一条可核查命令/测试输出；`complete` 仍走现有证据门，不能只写“已完成”。

**验收**
- 10 个固定用例：5 个应自动续跑至完成，3 个应因无进展停止，2 个应因预算停止；全部有事件与审计。
- 不出现无限续跑；单 Goal 最大轮次可配置，默认 8。
- `tests/test_goal*` 与 `test_autopilot*` 零回归。

### P2-D 本地小任务与 token 成本

**交付**
1. 本地 10 任务集：单文件修复、双文件小功能、测试生成各若干；固定 MiniCPM5-2B Q4，温度 0，禁用网络。
2. 优化工具循环：减少无效 `repo_map` 全量注入；首轮只给相关文件 + 测试入口；工具结果按需截断；重复读同一文件命中上下文缓存。
3. 成本基线：同一批 10 任务分别跑 Phase 1 配置与 Phase 2 配置，记录 prompt/completion token 与单价；没有账单时用公开价目，标注“估算”。
4. 本地体验：在设置页显示“本地小任务预计 60s 内/超出”，不承诺云端同等质量。

**验收**
- 本地 2B 小任务端到端 ≤60s（10 个中至少 8 个；p50 ≤50s）。
- token 成本较 Phase 1 基线 -30%（同一批任务、同一模型/路由策略）。
- 本地任务失败时明确标注“本地能力边界”，不静默回退云端。

## 4. 交付物清单

| ID | 交付物 | 主要文件 | 验收测试 |
|---|---|---|---|
| P2-A1 | 50 条检索查询集 | `evals/context/queries.jsonl` | 人工复核 + `eval_recall.py` |
| P2-A2 | 召回评估脚本 | `scripts/eval_recall.py` | 输出 recall@1/5/10、MRR |
| P2-A3 | 索引增强 | `src/spark/semantic_index.py` | `tests/test_semantic_index.py` + 新 recall 测试 |
| P2-B1 | TTFT 阶段遥测 | `src/spark/otel.py`、`core/loop.py` | `tests/test_otel.py` |
| P2-B2 | 模型记分牌与路由 reason | `src/spark/providers/routing.py`、`evals/models/scoreboard.json` | `tests/test_reasoning.py` |
| P2-B3 | 前缀/检索缓存 | `providers/*`、`semantic_index.py` | `tests/test_prompt_cache.py` + 新缓存测试 |
| P2-C1 | Goal 自动续跑 | `core/loop.py`、`tools/goal.py`、`store` | `tests/test_goal_auto.py` |
| P2-D1 | 本地 10 任务集 | `evals/local_tasks/` | 真实 GGUF 跑通 |
| P2-D2 | 成本基线报告 | `docs/mvp/PHASE2-BENCHMARK.md` | 可复跑命令 + 数字 |

## 4.1 W1 已产出的基线（2026-12-10）

- 50 条查询集：`evals/context/queries.jsonl`；评估脚本：`scripts/eval_recall.py`。
- 原始 BM25：`recall@10 = 62.0%`；增强后（同义词/意图/路径先验/标识符）：**86.0%**（Spark 80%、itsdangerous 100%、click 80%、jsonlog 90%），过 80% 门禁。
- 记录：`docs/mvp/PHASE2-BASELINE.md`；证据：`docs/mvp/artifacts/recall-50.json`。
- 其余门禁实测见 `docs/mvp/PHASE2-RESULTS.md`：TTFT 未达标、本地 2B 未测量、成本未证明、Goal 10/10。

## 5. 四周节奏

| 周 | 主任务 | 周末必须留下的证据 |
|---|---|---|
| W1 | 建 50 查询集、recall harness、TTFT 阶段埋点、10 任务成本基线 | 基线数字（recall、TTFT、token、本地耗时）落盘；不先改索引 |
| W2 | 索引增强 + 路由记分牌 + 前缀/检索缓存 | recall@10 首次过 80%；TTFT 阶段能拆出瓶颈 |
| W3 | GoalRunner + 停止条件 + 本地小任务优化 | 10 个 Goal 用例通过；本地 p50 进 60s |
| W4 | 复跑全部门禁、修回归、写 Phase 2 收尾 | 四项硬指标同批复跑；未达标项写清原因，不造数字 |

## 6. 测量协议

- 所有延迟数字必须来自真实流式请求，不用 mock；记录机器规格、provider、模型、时间窗口。
- `recall@10` 必须用冻结查询集；改查询集要版本化，不能跑完再改答案。
- token 成本必须同任务、同模型、同轮次上限；没有账单时用公开价目并标注估算。
- 每次门禁报告附复跑命令与 JSON 输出路径；报告里的数字必须能从文件里追到。
- 任何指标未达标，先写失败原因与下一步，不用“接近达标”替代。

## 7. 风险与停止条件

| 风险 | 处理 |
|---|---|
| 免费模型限流/额度 | 保留 fallback；基准记录失败原因，不把 429 算成模型能力差 |
| TTFT p50 2.5s 在跨境网关上不可达 | 路由到更快模型或本地；报告分开写“网关耗时/模型耗时”，不混为一个数 |
| 本地 2B 60s 不可达 | 先优化工具轮次与上下文；若仍不可达，明确写“未达标”，不调低任务难度 |
| 索引增强过拟合 50 条查询 | 留 10 条 holdout，最终报告分 train/holdout；holdout 掉太多就回退 |
| Goal 自动续跑失控 | 默认最大 8 轮、连续 2 轮无进展停止、预算硬停；后台续跑默认关闭，用户点“继续”才开 |

## 8. Phase 2 退出标准

Phase 2 只有同时满足以下条件才算收尾：

1. `recall@10 ≥80%`（50 条冻结查询，含 holdout）。
2. 云 TTFT p50 ≤2.5s、p95 ≤6s（≥30 次真实采样）。
3. 本地 2B 10 个小任务至少 8 个 ≤60s，p50 ≤50s。
4. 同批 10 任务 token 成本较 Phase 1 基线 -30%。
5. Goal 10 个用例全过，无死循环、无无证据完成。
6. 全量非浏览器测试与相关 UI 测试零回归；新增能力有真实链路证据。

未满足任一条，Phase 2 不进入 Phase 3；先写缺口与复跑计划。
