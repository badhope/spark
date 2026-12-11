# Spark 1.5.33 验收记录

日期：2026-12-11
版本：`1.5.33`
范围：`grep(path=文件)` 工具修复；第三方 `python-dotenv` 真实仓库基准通过。

## 变更

1. `src/spark/tools/search.py`
   - `grep_tool()` 在 `base.is_file()` 时直接调用 `_grep_file()`，不再交给 `os.walk()`。
   - 单文件搜索仍遵守 `glob` 过滤、保护路径和搜索预算；目录搜索路径不变。
2. `tests/test_search_web.py`
   - 新增 `test_grep_single_file_path`，断言 `path="src/app.py"` 返回 `src/app.py:2: ...`。
3. 第三方基准证据
   - `docs/mvp/artifacts/longtask/thirdparty-dotenv-v10/report.json`：`passed=true`。
   - 模型 `qwen3.8-max`，3 轮、98 次工具调用、4 个源文件、1,892.0s、2,031,086 total tokens。
   - 独立 `python -m pytest -q`：295 passed, 1 skipped。

## 验证

- 定向：`tests/test_search_web.py` 14 passed；`test_autopilot.py` + `test_cli_autopilot.py` 共 31 passed；合计 45 passed。
- 非 UI 全量：`PYTHONPATH=src python -m pytest -q -k "not ui"`，**2121 passed、17 skipped、168 deselected、3 warnings，699.82s**，无失败。
- 部署：`scripts/deploy-ops.sh`，时间戳 `20261211-103027`；`/api/status` 返回 `version=1.5.33`。
- 生产冒烟：`POST /api/chat` 用 `{"prompt":"只回复 OK"}` 返回 `context`、`text_delta`，最终 `turn_end` 文本为 `OK`。

## 第三方基准

`docs/mvp/artifacts/longtask/thirdparty-dotenv-v10/report.json` 为 `passed=true`：

- 模型：`qwen3.8-max`；3 轮、98 次工具调用、4 个源文件、1,892.0s。
- token：105 次记录，2,016,411 input / 4,827 output / 2,031,086 total。
- 独立验证：`python -m pytest -q` 最终 295 passed、1 skipped；`last_test_ok=true`。
- 成本：`cost_usd=0.0`，端点没有返回可对账的美元成本；本轮只能按 token 记账，`--max-cost-usd` 的扣费对账仍未完成。


## 备注

- 第三方基准运行环境里，`tests/test_cli.py::test_file_option_expands_user` 会因 `HOME` 被覆盖后找不到 editable `dotenv` 脚本；模型补了只调整 `PATH`、不改断言的根 `conftest.py`。这是环境兼容垫片，不是测试豁免。
- 这次通过证明的是“健康模型 + 真实上游仓库 + 依赖安装”这一层；模型健康受线路配额影响，`Agents-A1` 当日配额耗尽时不应拿 fallback 结果冒充通过。
