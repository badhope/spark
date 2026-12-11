# 评测发布门禁

## 目的

把“Agent 是否变强”从个案判断变成发布前能失败的数据检查。门禁只读分数卡，不调用模型，不会伪造或补跑分数。

## 命令

```bash
# 最低要求：非空、pass@1 达到 1.0
PYTHONPATH=src python scripts/check_eval_gate.py \
  --scorecard src/spark/evals/scorecards/team-pilot-2026-12-11.json

# 团队能力发布：必须含 team task
PYTHONPATH=src python scripts/check_eval_gate.py \
  --scorecard src/spark/evals/scorecards/team-matrix-2026-12-11.json \
  --require-team

# 恢复能力发布：还必须有通过的恢复样本
PYTHONPATH=src python scripts/check_eval_gate.py \
  --scorecard src/spark/evals/scorecards/longtask-2026-12-11.json \
  --require-recovery
```

失败返回非 0，并列出具体原因：空卡、pass@1 不足、没有 team task、没有 recovery 样本、`passed > total`。

矩阵是实验卡时可以用 `--min-pass-at-1 0.85` 显式接受已记录的 provider 侧缺口；默认仍是 `1.0`，不能用调阈值掩盖未知失败。

## 接入方式

默认不塞进 `deploy-ops.sh`：真实评测要跑模型、消耗额度，不是每次热修都必须重跑。发布一个“Agent 能力增强”版本时，先把真实评测卡和门禁结果写进验收，再部署。纯 UI/文档/安全修补可以不跑模型，但不得声称能力提升。

## 边界

- 门禁只检查卡片自报的 `pass@1`/`tasks`/`recovery`，不证明卡片来源；卡片必须由 `scripts/run_team_eval.py`、`scripts/run_team_matrix.py`、`scripts/build_team_scorecard.py`、`scripts/build_team_matrix_scorecard.py` 生成。
- `cost_usd` 不是账单；门禁不检查金额。
- 单模型卡不能当多模型矩阵；矩阵卡会在 `known_issues` 里如实标注缺口。
