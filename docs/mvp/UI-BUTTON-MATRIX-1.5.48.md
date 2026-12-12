# Spark UI 按钮矩阵（1.5.48）

日期：2026-12-12  
范围：首页/对话壳、设置全部页面与 tab、工作台全部 tab。  
目的：把“自动化全量通过”与“每个按钮都验过”分开说清楚。

## 本轮新增

- `tests/test_ui_button_inventory.py`：真实浏览器打开三类界面，收集所有可见按钮，检查可访问名称、实际尺寸和挂载期 console/page error。
- 同一轮巡检发现并修复：设置 → 外观 → 展示里的“通知”开关只有 `role="switch"`，没有 `aria-label`；另外全局自动、自动审查、联网、格式化、各展示开关也补齐了独立名称。它们之前依赖外层文字，读屏和自动化都拿不到稳定名称。
- `test_settings_controls_are_clickable` 已去掉“每个 tab 只点前 10 个”的上限，改为逐项点击所有非破坏性可见控件；单条用例 104 秒通过。

## 覆盖矩阵

| 界面 | 已做 | 未做/不冒充 |
| --- | --- | --- |
| 首页/对话 | 核心壳、发送消息、工具调用、命令面板、空态快捷入口、Vim 键、目标恢复 | 每个附件/图片历史分支不是逐项点击 |
| 设置 | 3 个一级页、全部 tab 渲染；所有非破坏性可见控件逐项点击；MCP、模型档案、模型扫描、记忆归档/恢复、主题、移动全屏 | 删除、重置、清空、卸载、关闭、取消、停止只验证到确认/入口，不执行真实删除 |
| 工作台 | 10 个 tab 全量渲染；文件预览、终端命令、运行面板、交付队列/接受、移动账本 | 每个二级业务按钮的组合路径、外部网页、第三方 OAuth/支付/下载未逐项执行 |
| 可访问性 | 关键页 axe WCAG AA、横向溢出检查 | 未把全站每个控件都跑一遍 axe |

## 可重复命令

```bash
# 按钮清单 + 命名/尺寸/页面错误门禁
python -m pytest -q -s tests/test_ui_button_inventory.py

# 设置页全部非破坏性控件逐项点击
python -m pytest -q tests/test_ui_browser.py::test_settings_controls_are_clickable

# 模型设置、无障碍、清单
python -m pytest -q tests/test_ui_model_settings.py tests/test_ui_a11y.py tests/test_ui_button_inventory.py
```

## 最近结果

- `test_ui_button_inventory.py`：**317 个不同可见控件**，全部有名称且非零尺寸；通过。
- 设置点击 + 模型 + 无障碍 + 清单：**14 passed in 176.84s**。
- 之前全量基线：**2334 passed, 18 skipped**（扩展设置上限前的代码基线）。

## 结论口径

- 可以说：首页/设置/工作台的主流程和设置页全部非破坏性控件已自动验证。
- 不能说：所有按钮、所有外部依赖、所有破坏性动作都已成功执行。
- 破坏性动作和外部依赖必须单独标注；不能用“2334 passed”代替全按钮验收。
