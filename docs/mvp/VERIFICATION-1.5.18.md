# 1.5.18 验收记录

日期：2026-12-10

## 修复

- `generate_inline_edit` 调用 provider 时 `effort=None`：不向不支持 `reasoning_effort` 的模型传该参数，避免推理内容混进正文。
- `_clean` 从任意位置提取第一个代码围栏；解释性文字不再整段进入 diff。
- 新增回归测试：`test_inline_edit_extracts_code_from_reasoning_prose`。

## 验证

```bash
PYTHONPATH=src python3 -m pytest tests/test_inline_edit.py -q
```

5 项通过。生产链路需等 1.5.18 部署后用 Agnes 复测。
