# Agent Teams 真实评测试点（1.5.38）

## 结论

1.5.38 把“团队评测”从临时冒烟变成可复现的运行器，并跑完 **3 个独立仓库 × Agents-A1 × sequential**：

- **pass@1 = 3/3**
- 三次都真实调用了 `team` 工具，2 名成员（implementer → verifier）均 `ok=true`
- 三次最终独立 `pytest` 都退出 0；测试文件改动符合任务“补必要回归测试”的要求
- 合计输入 token **192,709**、输出 **3,350**、工具调用 **74**、改动文件 **18**

这不是完整矩阵：只测了一个模型、只跑了 sequential，parallel 仍是待测轴。不能把这张试点卡当成“所有模型/模式都通过”。

## 运行结果

| 夹具 | 团队耗时 | 工具 | 改动文件 | 输入/输出 token | team_id | 结果 |
|---|---:|---:|---:|---:|---|---|
| `shop-refactor` | 218.3s | 18 | 6 | 67,857 / 814 | `f6b2516c29ff` | passed，新增 4 条回归测试 |
| `ledger-normalize` | 376.2s | 35 | 5 | 66,641 / 1,618 | `8531ca1b26e7` | passed，测试文件未改 |
| `textcase-refactor` | 130.8s | 21 | 7 | 58,211 / 918 | `a29f739f9913` | passed，新增 6 条回归测试 |

- 工具数来自 `spark exec --json` 事件里的 `tool_start` 去重计数，不采信模型自述。
- 改动文件来自 git status/diff；测试由 runner 在模型结束后独立执行，exit 0 才算通过。
- `shop-refactor` 首次运行 700.4s、49 工具、176,088/1,800 token，团队本身 `ok=true`、最终 18 passed；但 runner 当时把所有 `tests/` 改动判为失败，与任务要求冲突，记录为 `shop-refactor-sequential-policy-failed`。新增 `--allow-test-changes` 后复跑为 218.3s 的正式样本；原始误判报告没有删除。

## 为什么要先做 sequential

现有团队协议里 `parallel` 适合互不依赖的切片，`sequential` 才支持“实现者完成后再验收”的依赖链。这 3 个夹具都要求跨模块一致性和独立测试验收，sequential 是正确语义；用 parallel 硬拆会造成验收者看不到实现结果，数字没有意义。

parallel 轴需要独立切片的夹具（例如两个模块各自修改、互不依赖）后再跑，不能拿这 3 个依赖任务冒充。

## 新增脚本

```bash
# 单任务
PYTHONPATH=src python scripts/run_team_eval.py \
  --fixture evals/long_tasks/shop-refactor \
  --config /tmp/prod-team-eval.toml \
  --mode sequential --allow-test-changes

# 矩阵（多配置/多模式/多夹具；失败单元保留）
PYTHONPATH=src python scripts/run_team_matrix.py \
  --config agents-a1=/tmp/prod-team-eval.toml \
  --fixtures shop-refactor,ledger-normalize,textcase-refactor \
  --modes sequential --allow-test-changes

# 从报告生成分数卡
PYTHONPATH=src python scripts/build_team_scorecard.py \
  --report docs/mvp/artifacts/team-eval/shop-refactor-sequential/report.json \
  --report docs/mvp/artifacts/team-eval/ledger-normalize-sequential/report.json \
  --report docs/mvp/artifacts/team-eval/textcase-refactor-sequential/report.json
```

运行器会复制夹具到 `/tmp`、初始化 git、注入 `.claude/agents/{implementer,verifier}.md`，并要求 lead 恰好调用一次 `team`；没调用视为 `team_not_used`，不会悄悄退回 `task`。

## 边界

- **单模型**：只跑了 `Agents-A1`，没有 qwen/deepseek 等第二模型。
- **单模式**：只跑了 sequential；parallel 未跑。
- **夹具非第三方**：3 个独立仓库仍是受控夹具，没有依赖安装/lockfile/复杂 CI。
- **成本金额**：`cost_usd=0.0` 是估算字段，不当作 provider 真实账单。
- **人工介入**：3 次均为 full-auto，没有人工审批；这不等于所有任务都不需要人。
- **样本量**：3 个任务只能说明这条链路可用，不能给模型排名。

## 下一步

补 parallel-safe 夹具，跑至少 2 个模型 × 3 任务 × 2 模式，并把 `team-pilot` 的 pass@1/token/恢复阈值接入发布门禁；当前这张卡只作为 sequential 试点，不作为完整矩阵结论。
