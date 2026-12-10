# Spark 1.5.15 验收记录

> 日期：2026-12-10。仓库 `main` 已含自动检测、`.pypirc` 敏感文件修复、Phase 1 收尾与 Phase 2 计划。生产容器仍显示 `Spark 1.5.13`，因为 ops 只覆盖 `src`、未重装发行包；功能代码已部署，版本号不一致列为已知运维债。

## 1. 本轮变更

| 变更 | 证据 |
|---|---|
| 免费模型自动检测 | `src/spark/providers/probe.py`、`src/spark/web/_handlers_provider.py`、`src/spark/web/routes.py`；`POST /api/models/auto-select`；设置页 `data-testid="model-auto-select"` |
| 免费模型优先回退 | 模型发现时 free 模型进入 `fallback_models`；单模型 `free_quota_exhausted` 429 继续扫下一个；普通 429 停止 |
| `.pypirc` 凭据拦截 | `src/spark/sandbox.py` 的 `_SENSITIVE_NAMES`；`tests/test_privacy_ten_repos.py` 11 项 |
| Phase 1 收尾 | `docs/PHASE-1-CLOSEOUT.md`、`docs/mvp/PHASE1-AUT05.md` |
| Phase 2 计划 | `docs/PHASE-2-EXECUTION-PLAN.md` |

## 2. 测试与门禁

| 项 | 结果 |
|---|---|
| `tests/test_model_auto_select.py` | 5 passed |
| `tests/test_model_discovery.py` | 4 passed |
| `tests/test_privacy_ten_repos.py` | 11 passed |
| `tests/test_sandbox.py` + `test_hardening_regressions.py` | 79 passed |
| 前端 `npm run build` / i18n | 通过；i18n 1000 keys |
| 21 任务 AUT-05 | 首次 15/21 = 71.4%；失败基线 21/21；详见 `docs/mvp/PHASE1-AUT05.md` |
| 移动端 390×844 | 任务详情、队列、设置、演示卡、交付操作栏、终端、浏览器、登录页均通过真实截图 |
| 生产自动检测 | `POST /api/models/auto-select` 200；`selected=glm-5.3-free`，fallback `kimi-k3.1-pro-free` |

### 2.1 模型说明

- 免费三模型 `bailu-2.7-free`、`glm-5.3-free`、`kimi-k3.1-pro-free` 当日额度均在基准中耗尽（0 点重置）。
- 21 任务最终用账户内 `glm-5.3-flash` 跑完；网关 `cost_usd` 返回 0.0，无法给出金额。没有把 429/500 失败算成 Agent 代码失败。
- 生产默认模型仍是 `glm-4.5-flash`；自动检测只返回建议，需用户在设置页保存，符合“不静默改配置”。

## 3. 已知问题

1. 生产版本显示 `1.5.13`，与仓库 `1.5.15` 不一致；ops 只打包 `src`，需补发行包或版本注入。
2. AUT-05 的 6 个失败中 4 个是 240s 单轮超时（测试已转绿），2 个是模型 500/连接错误；没有把重试后通过算进 pass@1。
3. 21 任务合计 42 轮，不是单任务 20+ 轮；严格口径未满足。
4. 完成时间 -25% 无同口径基线，未证明；Phase 2 先建 TTFT/耗时基线。
5. `0 外发` 是 10 个合成仓库口径，真实仓库对抗仍未做。

## 4. 复跑

```bash
cd /home/user/Doubao/chats/38458725767400706/spark
pytest -q tests/test_model_auto_select.py tests/test_privacy_ten_repos.py tests/test_sandbox.py
python3 /tmp/run_aut05_local.py   # 或按 docs/mvp/PHASE1-AUT05.md
```
