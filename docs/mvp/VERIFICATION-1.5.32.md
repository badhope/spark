# 1.5.32 验收记录

日期：2026-12-11
主线：Autopilot 修复轮上下文与第三方仓库基准入口

## 改了什么

1. `render_repair_prompt()` 现在把当前工作区 diff 摘要渲染进修复轮提示词。此前函数接收了 `diff` 参数但没有使用，模型在修复轮只能看到失败测试，容易重复上一轮已经证明无效的改法。
2. `prompts/autopilot_repair.md` 增加“当前工作区变更”段，占位符 `<<DIFF_SUMMARY>>` 与 `render_repair_prompt()` 的替换键一致。
3. `scripts/run_autopilot_bench.py` 的最终独立测试改为按 fixture 声明的 shell 命令执行，不再用 `split()` 把 `PYTHONPATH=src python -m pytest` 拆成可执行文件名。

## 测试

- `tests/test_autopilot.py`：27 passed（新增 1 项修复轮 diff 断言）。
- `tests/test_cli_autopilot.py`：4 passed。
- 版本一致性与上述定向测试：37 passed。
- 非 UI 全量：2239 passed、17 skipped、3 warnings，506.03s；无失败。

## 第三方仓库基准

真实仓库 `python-dotenv` 的“来源行号”任务已准备在独立夹具中，覆盖 4 个源码文件（parser/main/`__init__`/cli）与依赖安装。第一次用 `Agents-A1` 运行在 3 轮 / 40 次工具调用 / 584.6s 后 failed：只改到 `parser.py` 3 行，测试仍报缺少导出。该失败与 1.5.31 的模型轮换无关，属于模型未把多文件改动收束完成。

后续用 `deepseek-v4.1-flash` 诊断时，首轮完成 4 个文件 / 130 行 / 23 次工具调用，但因 `Original(NamedTuple)` 上自定义 `__new__` 触发 `AttributeError`；修复轮尚未通过独立测试。运行期间编辑了提示词模板，导致该轮读取到未替换的 `<<DIFF_SUMMARY>>` 占位符，因此这次运行不作为 1.5.32 的验收结果。另一次干净重跑首轮 165.2s 内没有代码改动，上游响应不稳定。

完整的第三方仓库证据与失败模式见 [`THIRDPARTY-BENCH-2026-12-11.md`](THIRDPARTY-BENCH-2026-12-11.md)。

## 结论

1.5.32 是提示词上下文与基准脚本的补丁，不改变 Agent 工具协议、模型路由或沙箱边界。

生产部署：`20261211-090222`；`/api/status` 返回 `version=1.5.32`；`POST /api/chat` 用 `{"prompt":"只回复 OK"}` 冒烟返回 `context` 与 `text_delta`，最终 `turn_end` 文本为 `OK`。
