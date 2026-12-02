---
description: 跑当前改动的验收命令并给出证据表
agent: verifier
---

对当前工作区的改动执行验收：$ARGUMENTS

没有指定范围时，按改动文件推断相关测试；再跑 `ruff`、`lint-imports`、`check_complexity.py`。

按 verifier 的输出格式给表，最后给“通过/未通过”和最小修复建议。不要改文件，不要部署。
