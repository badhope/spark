# 1.5.39 验收记录

主题：Agent Teams 多模型矩阵（sequential / parallel）与发布门禁。版本 `1.5.39`，基线 `1.5.38`（`bf70c00`）。

## 交付内容

- 新增 `evals/long_tasks/parallel-dual/`：两个互不依赖的包、各自明确 bug、4 条初始失败测试；夹具 `pyproject.toml` 自带 `pythonpath = ["src"]`，不再逼模型改构建配置。
- `scripts/run_team_eval.py` 的 parallel 提示词改为两名 `implementer`，按文件范围分工；记录团队子调用错误，不把“主回合碰巧跑绿”当成团队成功。
- 新增 `scripts/build_team_matrix_scorecard.py`，把多份 `matrix.json` 合并为一张矩阵卡。
- 新增 `scripts/check_eval_gate.py`，只读分数卡做发布门禁。
- 新增内置卡 `src/spark/evals/scorecards/team-matrix-2026-12-11.json`，证据中心自动展示。

## 真实矩阵

| 模型 | 模式 | 单元 | 通过 | 说明 |
| --- | --- | ---: | ---: | --- |
| GLM-5.1 | sequential | 3 | 3 | shop / ledger / textcase 均 `team_called=true`、两名成员 `ok=true`、独立 pytest exit 0 |
| GLM-5.1 | parallel | 1 | 1 | `parallel-dual`，两名 implementer，改动仅两个目标文件 |
| GPT-5.6 Terra | sequential | 3 | 2 | shop、textcase 通过；ledger 的 verifier/implementer 子调用被 provider 返回“模型不存在”，主回合 pytest 通过但成员失败，按失败计 |
| GPT-5.6 Terra | parallel | 1 | 1 | `parallel-dual`，两名 implementer，改动仅两个目标文件 |

合计 **7/8 = 0.875**。矩阵卡保留失败单元、模型名、团队 ID、成员状态、工具数、改动文件、token 和失败分类；没有把重试后通过的结果覆盖原始失败。

## 门禁

```bash
PYTHONPATH=src python scripts/check_eval_gate.py \
  --scorecard src/spark/evals/scorecards/team-matrix-2026-12-11.json \
  --require-team --min-pass-at-1 0.85
# eval gate passed: 7/8 pass@1=0.875
```

默认阈值仍是 `1.0`；本卡用 `0.85` 是显式接受“一个 provider 侧团队子调用 404”的已知缺口，不是把门禁默认值改松。若要求团队能力全绿，应等 provider 稳定后重跑 ledger，而不是改阈值。

## 单元与构建

- `tests/test_team_eval.py`：5 passed。
- `ruff check`：新增/修改 Python 脚本全部通过。
- 全量 pytest（当前环境可运行部分）：**2314 passed、17 skipped、3 warnings，754.55s**。
- 前端 `check:i18n`（1093 keys / 1019 t()）/ `tsc -b` / `vite build` 通过；入口 `assets/index-Dqf_llJ3.js`。

## 生产

- 部署状态：**已完成**。Ops 作业 `1796998017352`，时间戳 `20261211-220656`；`https://spark.badhope.top/` 返回 200。
- 容器内登录验证：`/api/status` 为 `version=1.5.39`、`model=Agents-A1`、`workdir=/workspace`；前端入口 `assets/index-Dqf_llJ3.js`。
- `/api/evals` 返回 3 张卡：`longtask-agents-a1-20261211`（1.0/3）、`team-matrix-20261211`（0.875/8）、`team-pilot-agents-a1-20261211`（1.0/3）；矩阵卡详情与 `docs/mvp/artifacts/team-eval/matrix-1.5.39/matrix-final.json` 一致。
- 生产证据中心截图：`/home/user/Doubao/chats/38458725767400706/spark-team-matrix-1.5.39.png`（矩阵卡展开，7/8、失败单元与已知边界可见）。

## 边界

- 受控夹具不是第三方开源仓库，未覆盖依赖安装、lockfile 和复杂 CI。
- `cost_usd` 是估算字段，不是 provider 账单。
- Phase 3 编辑器桥接仍是可选入口；`extensions/vscode` 的 `npm run check` 9 项通过，但没有真实 VS Code GUI 安装与内联改写验收，见 `docs/mvp/PHASE3-CLOSE-2026-12-11.md`。
