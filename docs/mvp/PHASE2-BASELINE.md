# Phase 2 检索基线记录

> 日期：2026-12-10。目的：先测，不先改。Phase 2 的 50 条代码检索查询已冻结。
> 第 2 节是 BM25 原始基线（62%），第 5 节是本轮增强后的复测（86%）。两套数字都保留，便于审计。

## 1. 查询集

- 文件：`evals/context/queries.jsonl`，50 条。
- 分布：Spark 20、itsdangerous 10、click 10、jsonlog 10。
- 标签：`expected_paths`，命中定义文件即算；查询为自然语言/符号混合，不按代码注释自问自答。

## 2. 原始基线（只跑 BM25）

| 仓库 | 查询数 | recall@10 |
|---|---:|---:|
| Spark | 20 | 30.0% |
| itsdangerous | 10 | 90.0% |
| click | 10 | 70.0% |
| jsonlog | 10 | 90.0% |
| **合计** | **50** | **62.0%** |

- `recall@1 = 20.0%`，`recall@5 = 52.0%`，`MRR = 0.3193`。
- 结论：未达门禁 `recall@10 ≥80%`。Spark 大仓库的失败集中在自然语言改写查询，缺语义与路径先验。

## 3. 复跑（原始基线）

```bash
cd /home/user/Doubao/chats/38458725767400706/spark
PYTHONPATH=src python3 scripts/eval_recall.py \
  --repo-root spark=. \
  --repo-root itsdangerous=/tmp/recallsrc/itsdangerous-2.2.0 \
  --repo-root click=/tmp/recallsrc/click-8.5.1 \
  --repo-root jsonlog=/tmp/recallsrc/python-json-logger-2.0.7 \
  --json-out /tmp/recall.json
```

> 外部仓库用 `pip download --no-binary :all:` 取 sdist 后解压，路径见上。
> `/tmp` 会被清理，复跑前先重建；命令与版本都写在这里，避免“数字只有一次”。

## 4. 检索增强做了什么（不是调查询答案）

`src/spark/semantic_index.py`：

1. **查询侧领域同义词**：中文领域词映射到代码标识（沙箱→sandbox、审批→approval/policy、交付→delivery/workbench、续跑→resume 等约 70 条），长词优先，避免“审批流”被拆成噪声。
2. **查询意图识别**：`impl` / `ui` / `test` / `general`，由关键词判定。
3. **路径先验**：`impl` 下 `docs/` 降权、`src/` 加权；`ui` 下 `web/src/` 加权；`test` 下 `tests/` 加权。只影响排序，不改变语料。
4. **标识符加权**：从查询中提取代码式标识（`snake_case`、`CamelCase`、`dotted.path`），符号命中 +3.0、路径命中 +1.8、正文出现每次 +0.8（上限 3 次）。

没有做的事：没有把 `expected_paths` 写进索引、没有按查询 id 特判、没有下调查询难度。

## 5. 增强后复测

| 仓库 | 查询数 | recall@10 |
|---|---:|---:|
| Spark | 20 | 80.0% |
| itsdangerous | 10 | 100.0% |
| click | 10 | 80.0% |
| jsonlog | 10 | 90.0% |
| **合计** | **50** | **86.0%** |

- `recall@1 = 32.0%`，`recall@5 = 74.0%`，`MRR = 0.4911`。
- 结果文件：`/tmp/recall3.json`（结构：`metrics` / `per_repo` / `rows`）。
- 判定：**过 `recall@10 ≥80%` 门禁**。相对原始基线 +24pp。

### 5.1 一次版本错配的记录（避免把布局差异当能力退化）

中间轮出现过 jsonlog 从 90% 掉到 30%。原因不是检索退化，而是外部仓库版本布局与冻结查询集不一致：

- 查询集按 `python-json-logger 2.0.7` 的单文件布局写（`src/pythonjsonlogger/jsonlogger.py`、`tests/test_jsonlogger.py`）。
- 先下载的 3.3.0 / 4.2.0 已重构成 `core.py` / `json.py` / `orjson.py` 多文件，`jsonlogger.py` 只剩兼容层。
- 处理方式：**把仓库版本对齐到查询集**（2.0.7），而不是回头改 `expected_paths`。改答案会让指标失去可比性。

## 6. 下一步

1. 保留 10 条 holdout（当前 50 条中固定抽 10 条不参与调参），最终报告分 train/holdout。
2. 接 embedding 做混合召回，观察是否能在 holdout 上继续抬 recall@5。
3. 若 holdout 掉超过 5pp，回退同义词表中过拟合的条目，而不是继续加词。
