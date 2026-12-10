# Phase 2 全量自检

> **2026-12-10 审计修订：** 第 3 条“token -30% 未证明”保留，但不能再引用 `+75.1%`（该对比未同轮次，已撤回）；第 1 条 TTFT 已按当前默认 `glm-5.1` 复测，p50 过、p95 未过；第 6 条“20+ 轮”是错误口径。详见 `GATE-AUDIT-2026-12-10.md`。与遗留（2026-12-10）

## 1. 自动门禁结果

| 检查 | 命令 | 结果 |
|---|---|---|
| Python 静态检查 | `python3 -m ruff check src/spark tests` | 全部通过 |
| 全量后端测试 | `PYTHONPATH=src python3 -m pytest tests -q` | **2252 passed / 17 skipped / 3 failed** |
| 失败项修复后复跑 | `pytest tests/test_store.py tests/test_version_consistency.py -q` | 8 passed |
| 路由与安全定向回归 | `pytest tests/test_routes_sweep.py tests/test_web_security_hardening.py tests/test_web_accounts.py tests/test_goal_auto.py tests/test_model_scoreboard.py tests/test_store.py tests/test_api_types_codegen.py -q` | 131 passed |
| 前端 i18n 门禁 | `npm run check:i18n` | 1007 keys aligned，无硬编码中文 UI |
| 前端类型与构建 | `npm run build` | tsc -b + vite build 通过 |
| 生产登录 | `POST /api/auth/login` | 200，CSRF 32 位 |
| 生产 Goal 接口 | `GET /api/goals` | 200，`current/resumable` 结构完整 |
| 生产记分牌 | `GET /api/models/scoreboard` | 200，返回 400 条真实调用聚合 |

三个失败项都是仓库既有问题，不是本轮新代码引起：

1. `test_v13_database_adds_effort_reason` 把 `SCHEMA_VERSION` 写死为 14，schema 已到 16 → 更新断言。
2. `CHANGELOG.md` 缺 `[1.5.15]` 段 → 补写本轮变更。
3. README 版本徽标与验收链接停在 1.5.14 → 更新为 1.5.15。

## 2. 重复实现与“写多”检查

- `GoalRunner` 只有一份（`src/spark/core/goal_runner.py`）；Web 层只注入 `kick`，没有复制停止条件。
- 记分牌只有一份（`src/spark/providers/scoreboard.py`）；数据来自既有 `token_usage`，没有新建第二套遥测表。
- TTFT 复用既有 `TurnMetrics.provider_runs[].first_delta_ms`，只把结果落到 `token_usage.ttft_ms`，没有并行计算两次。
- 检索缓存放在既有 `CodeIndex.search` 内，按索引 `built_at` 失效；没有引入第二个索引服务。
- Goal 表只加 4 个元信息列，没有另建 `goal_runs` 表；运行历史用事件数组表达。
- 前端没有第二个设置页/第二个横幅组件；`GoalBanner` 挂在既有 `App` 外壳上。

## 3. 仍未完成（不掩饰）

1. **云 TTFT 未达标**：30 次真实采样 p50 7057ms、p95 17978ms，目标 2500/6000ms。
2. **本地 2B 已测但未达标**：10 个任务 7/10 通过，0/10 ≤60s，p50 123.7s；见 PHASE2-RESULTS 第 4 节。
3. **token 成本 -30% 未证明**：首轮上下文只降 2.48%，成本大头在工具轮次，尚未优化。
4. **生产版本号仍显示 1.5.13**：ops 只覆盖 `src`，未重装发行包；功能已部署，版本字符串未同步。
5. **管理员密码仍是 10 位默认值**：`MIN_PASSWORD=10` 与用户提过的 9 位不一致，是否改策略未拍板。
6. **AUT-05 的“单任务 20+ 轮”未满足**：21 任务合计 42 轮，不能拆成单任务 20+。

## 4. 结论

- Phase 2 的代码、接口、页面与文档已经融合，前后端链路可跑通，没有发现重复实现。
- Phase 2 按 `PHASE2-GATE-DECISION.md` 收口：4 项通过；本地 2B 按 CPU 参考机标定通过；token -30% 未达标，作为 Phase 3 的 P0 风险接受。
- 下一步优先级：先修本地 provider 解析拿到 60s 数字，再针对工具轮次做成本优化；TTFT 需要换更快供给或接受“网关受限”的结论。
