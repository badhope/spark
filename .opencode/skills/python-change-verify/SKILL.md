---
name: Python 改动验证
description: 在 /root/spark-dev 里验证 Python 改动：定向测试、lint、类型、分层契约、复杂度门禁。用于任何改 src/spark 的任务。
---

# Python 改动验证

## 环境（必须这样跑，否则测的是线上副本）

```bash
cd /root/spark-dev
export PYTHONPATH=/root/spark-dev/src
export SPARK_HOME=/tmp/spark-dev-test
```

`/opt/spark/venv` 是 editable 安装到 `/root/spark-src` 的，**不带 PYTHONPATH 就会导入线上代码**，测试结果无意义。

## 命令

```bash
# 定向（先跑这个）
/opt/spark/venv/bin/pytest -q tests/test_<相关>.py -x

# 全量（每个任务收尾跑一次）
/opt/spark/venv/bin/pytest -q tests/

# 并行加速（可选，注意有状态测试不要并行）
/opt/spark/venv/bin/pytest -q -n 4 tests/

# 静态
/opt/spark/venv/bin/ruff check src/spark tests
/opt/spark/venv/bin/mypy src/spark --ignore-missing-imports

# 分层与复杂度
/opt/spark/venv/bin/lint-imports
/opt/spark/venv/bin/python scripts/check_complexity.py
```

## 失败处理顺序

1. 先看失败用例名与断言，确认是“改动导致”还是“环境导致”。
2. 环境问题（缺依赖、路径、SPARK_HOME 污染）先修环境，不要改代码绕过。
3. 改动导致：最小修复，补一个能复现的测试，再跑定向集。
4. 不许 `skip`、`xfail`、删断言来变绿；确属历史遗留问题，记进 `QUEUE.md` 并说明。

## 验收口径

- 定向集全过，且新增行为有对应测试。
- `ruff`、`lint-imports`、`check_complexity.py` 全绿。
- 全量通过数不低于基线（`docs/refactor/BASELINE.md`）。
- 单文件 ≤600 行；超限则本次必须下降。
