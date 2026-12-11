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

## 结论

第三方仓库 + 依赖安装这一层仍未通过。当前证据只能说明：受控仓库上的长任务能力没有自动迁移到真实上游仓库；模型配额、fallback 模型能力和首轮工具调用收束都会影响结果。1.5.32 先把已确认的修复轮上下文缺口补上（渲染 diff 摘要），并把基准脚本的最终测试入口修好；下一次应在模型健康、且运行期间不改提示词模板的条件下重跑。
