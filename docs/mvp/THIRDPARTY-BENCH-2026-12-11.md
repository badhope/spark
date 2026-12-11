# 第三方开源仓库基准：python-dotenv 来源行号

日期：2026-12-11
仓库：`https://github.com/theskumar/python-dotenv`
基线：`4fbc6ff07215367ece731006855e732d1405992c`
夹具：`/home/user/Doubao/chats/38458725767400706/thirdparty-bench/dotenv-task`（源码 + 任务测试，不在 Spark git 内）

## 任务

在真实上游仓库上实现 `.env` 语句来源行号：

1. `parser.Original` 增加 `end_line`，多行引号值覆盖到结束行；
2. `dotenv.main` 增加 `dotenv_values_with_sources()`，返回 `SourceValue(value, line, end_line)`；
3. 从 `dotenv` 顶层导出该函数；
4. `dotenv list` 增加 `--show-source`，输出 `行号:KEY=VALUE`。

测试文件 `tests/test_benchmark_sources.py` 固定，不允许改测试；独立验证用 `python -m pytest -q`。依赖安装入口是 `requirements-bench.txt`（click、pytest）。

## 结果

### 尝试 1：Agents-A1

- 轮次：3（13 / 15 / 12 次工具调用），总耗时 584.6s。
- 改动：只到 `src/dotenv/parser.py` 3 行。
- 最终独立测试：收集期仍报 `cannot import name 'dotenv_values_with_sources'`。
- 状态：`failed`，最后错误 `连续 2 轮模型/运行错误，最后错误：turn exceeded total runtime of 300s`。
- 证据：`docs/mvp/artifacts/longtask/thirdparty-dotenv/{state.json,run.ndjson}`。

这次运行没有拿到 `report.json`：基准脚本当时用 `test_command.split()` 执行最终测试，`PYTHONPATH=src python -m pytest` 被拆成可执行文件名，脚本在写报告前崩溃；该入口已在 1.5.32 修复为 shell 命令。

### 尝试 2：Agents-A1 → glm-5.1

- 上游返回 `free_quota_exhausted`，主模型不可用，路由反复切到 `glm-5.1`。
- 9 次 token 记录、103,393 input、142 output，首轮 160.1s 内没有代码改动，手动停止。
- 结论：主模型配额耗尽时，该任务不能作为模型能力基准；只能作为 fallback 行为观察。
- 证据：`docs/mvp/artifacts/longtask/thirdparty-dotenv-v2/`。

### 尝试 3：deepseek-v4.1-flash

- 首轮 23 次工具调用，改到 4 个文件、130 行，方向完整。
- 但 `Original(NamedTuple)` 上自定义 `__new__` 触发 `AttributeError: Cannot overwrite NamedTuple attribute __new__`，独立测试失败；修复轮尚未通过。
- 运行期间热编辑了修复轮模板，第二轮读到未替换的 `<<DIFF_SUMMARY>>` 占位符；该次运行不作为验收证据。
- 证据：`docs/mvp/artifacts/longtask/thirdparty-dotenv-v3/`。

### 尝试 4：deepseek-v4.1-flash 干净重跑

- 首轮 7 次 token 调用、71,404 input、102 output，165.2s 内没有代码改动，手动停止。
- 上游响应不稳定，未形成可用结论。
- 证据：`docs/mvp/artifacts/longtask/thirdparty-dotenv-v4/`。

### 尝试 5：健康模型筛选

在 `python-dotenv` 上继续重跑前，先用直连 `/v1/chat/completions` + `read_file` 工具做健康探测：

- 可用且返回工具调用：`glm-5.4` 2.66s、`glm-5.3` 3.12s、`deepseek-v4-pro` 3.15s、`minimax-m4` 1.95s、`qwen3.8-max` 3.17s、`Sage-A1.5` 1.65s、`cf-qwen3.8-27b` 1.97s、`intern-s2` 2.12s、`MiniMax-M3` 3.53s、`deepseek-v4.1-flash` 10.83s。
- 不可用/不健康：`Agents-A1` 返回 `free_quota_exhausted`；`kimi-k2.7-code` 额度耗尽；`kimi-k3.1-pro-free` 未返回工具调用；`glm-5.3-flash` 返回空内容；`bailu-2.9-preview` 工具调用延迟 11.12s。

后续 `deepseek-v4-pro`、`glm-5.4`、`minimax-m4` 和 `qwen3.8-max` 都在真实基准上出现过首轮长时间流式输出或读文件过多、暂不产生 diff 的情况；`qwen3.8-max` 是唯一在 3 轮内完成 4 个源文件并让全量测试通过的模型。

### 尝试 6：qwen3.8-max（通过）

- 配置：`/tmp/prod-agents-long-qwen9.toml`，主模型 `qwen3.8-max`，`fallback_models=[]`，`effort=low`，`tool_preset=coding`，`max_tool_rounds=40`，轮超时 900s，任务超时 2400s。
- 结果：`status=passed`，`last_test_ok=true`，3 轮、98 次工具调用、4 个源文件（`src/dotenv/{__init__,cli,main,parser}.py`）、15 个变更文件（含 editable 安装产生的 egg-info、模型补的 PATH `conftest.py`；`tests_changed=[]`）。
- 独立验证：`python -m pytest -q` 最终 **295 passed, 1 skipped**；模型自己也在第 2 轮跑到同样结果。
- 规模：1,892.0s；105 次 token 记录、2,016,411 input / 4,827 output / 2,031,086 total；`report.json` 为 `passed=true`。
- 证据：`docs/mvp/artifacts/longtask/thirdparty-dotenv-v10/{state.json,run.ndjson,report.json}`。

这次运行暴露并修掉了一个真实的 Agent 工具缺陷：`grep(path=文件)` 之前走 `os.walk`，传单文件时永远 `no matches`，模型在真实仓库里反复重试同一条搜索。1.5.33 已改为单文件直接扫描，并补 14 项搜索回归测试（含新增单文件用例）。

另外，`tests/test_cli.py::test_file_option_expands_user` 在容器里会因 `HOME` 被覆盖后找不到 editable 安装的 `dotenv` 脚本；模型补了只调整 `PATH`、不改断言的根 `conftest.py`。这是环境兼容垫片，不是测试豁免；为让最终全量测试可重复，运行环境里还安装了指向当前工作区的 `/usr/local/bin/dotenv` 包装器。

## 结论

第三方真实开源仓库 + 依赖安装基准 **已通过**：`qwen3.8-max` 在 `python-dotenv` 上游仓库完成 4 个源文件，3 轮、98 次工具调用、1,892s，独立全量测试 295 passed。此前失败的原因分成三类：主模型配额耗尽、fallback 模型能力不足、以及 `grep` 单文件路径这一真实工具缺陷；后者已在 1.5.33 修复。

