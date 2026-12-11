# Long-task Autopilot fixtures

三个独立于 Spark 源码的夹具，用来验收 Autopilot 的长任务能力。每个目录都有
`task.json`（id、prompt、test_command）、一个小的多模块 Python 包、会失败的测试和
`pyproject.toml`。

| 目录 | 考点 | 初始失败 |
|---|---|---|
| `shop-refactor` | 5 个模块统一折扣/税费/四舍五入，跨模块一致 | 7 |
| `ledger-normalize` | 金额/日期解析统一，3 个导入/报表共用 | 4 |
| `textcase-refactor` | 6 个调用方统一 Unicode slug | 8 |

运行：

```bash
PYTHONPATH=src python3 scripts/run_autopilot_bench.py \
  --fixture evals/long_tasks/shop-refactor \
  --config /tmp/prod-agents-long.toml \
  --max-turns 8 --turn-timeout 240 --task-timeout 1200 \
  --min-tool-calls 20 --min-files 3
```

脚本把夹具复制到 `/tmp`，初始化 git 基线，走真实 `spark autopilot` CLI；结束后从状态
账本统计工具调用，检查测试文件没被改，再独立重跑 pytest。报告默认写到
`docs/mvp/artifacts/longtask/<task>/report.json`。

这些是受控的独立仓库，不是第三方开源项目；依赖安装、lockfile、复杂 CI 和真实历史
噪声不在覆盖范围内。结果与边界见 `docs/mvp/LONG-TASK-2026-12-11.md`。
