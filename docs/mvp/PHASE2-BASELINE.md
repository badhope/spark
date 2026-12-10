# Phase 2 W1 基线记录

> 日期：2026-12-10。目的：先测，不先改。Phase 2 的 50 条代码检索查询已冻结，当前索引只启用 BM25（未接 embedding），得到可复跑的 `recall@10` 基线。

## 1. 查询集

- 文件：`evals/context/queries.jsonl`，50 条。
- 分布：Spark 20、itsdangerous 10、click 10、jsonlog 10。
- 标签：`expected_paths`，命中定义文件即算；查询为自然语言/符号混合，不按代码注释自问自答。

## 2. 当前结果

| 仓库 | 查询数 | recall@10 |
|---|---:|---:|
| Spark | 20 | 30.0% |
| itsdangerous | 10 | 90.0% |
| click | 10 | 70.0% |
| jsonlog | 10 | 90.0% |
| **合计** | **50** | **62.0%** |

- `recall@1 = 20.0%`，`recall@5 = 52.0%`，`MRR = 0.3193`。
- 结论：**未达 Phase 2 门禁 `recall@10 ≥80%`**。这不是“索引无效”，而是当前只走 BM25、没有向量语义召回；Spark 大仓库的失败主要集中在自然语言改写查询。

## 3. 复跑

```bash
cd /home/user/Doubao/chats/38458725767400706/spark
PYTHONPATH=src python3 scripts/eval_recall.py \
  --repo-root spark=. \
  --repo-root itsdangerous=/tmp/aut05-local/aut05-tasks/itsdangerous-01 \
  --repo-root click=/tmp/aut05-local/aut05-tasks/click-04 \
  --repo-root jsonlog=/tmp/aut05-local/aut05-tasks/jsonlog-05 \
  --json-out /tmp/recall.json
```

## 4. 下一步（按 Phase 2 计划）

1. 接回 embedding（`make_embedder` / 现有知识库端点），保持 BM25 兜底；比较 BM25 vs BM25+向量。
2. 查询意图分流：符号名/路径查询走精确/路径先验；自然语言查询走向量。
3. 符号一跳扩展与 RRF 融合；保留 `BM25_WEIGHT`/`VECTOR_WEIGHT` 可配置。
4. 用同一 50 条查询复跑，目标 `recall@10 ≥80%`；若 Spark 仍低，先拆解失败查询，不调查询集答案。
