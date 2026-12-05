# M4 推理路由与会话覆盖

> M1 定义模型支持哪些 effort 档；M4 决定这一次到底用哪一档。
> 路由本身不新增模型目录，也不改变 Provider 协议：每轮只重写
> `provider.stream(..., effort=...)` 的入参。

## 1. 决策顺序

1. **会话覆盖**：`sessions.effort_override`。
   - `low/medium/high`：用户锁定，本轮不再自动升降；
   - `""` / `auto`：跟随全局基线并自动路由。
2. **全局基线**：`agent.effort`（设置页的低/中/高）。
3. **任务分类**（仅自动模式）：
   - 问候、单行问答、无代码痕迹的短请求 → 基线降一档；
   - 出现两个以上硬信号（重构/修复/迁移/并发/traceback/pytest/文件路径/长文）
     → 基线升一档；
   - 其余保持基线。
4. **失败升档**（仅自动模式）：一轮工具结果出现 `ok=false`，下一轮升一档，
   封顶 `high`。成功的 turn 不升档；下一 turn 重新按新输入分类，自然降档。
5. **能力归一化**：最终档位仍交给
   `ModelCapabilities.resolve_reasoning()`；`reasoning_levels=[]` 时完全不发
   effort 参数。

## 2. 落点

- `core/reasoning.py`：`classify()` / `initial_effort()` / `escalate()`，纯函数，
  无模型调用。
- `core/loop.py`：`_reasoning_effort()` 在首轮分类，`_note_reasoning_outcome()`
  在工具轮失败后升档；`_stream_extra` 只在 provider 的 `stream` 签名接受
  `effort` 时透传。
- `core/turn_control.py`：串行和只读并发批次都汇总 `tool_end.result.ok`，
  失败统一记一次，避免多个失败工具重复升档。
- `web/_handlers_sessions.py`：`POST /api/sessions/effort`，忙时 409。
- `web/state_parts/status.py`：`effort_base` / `effort_mode` / `turn_effort`。
- `web/src/components/EffortPicker.tsx`：Composer 内的会话级选择器；模型不声明
  reasoning levels 时不显示。

## 3. 边界

- 会话固定档优先于任务分类和失败升档；全局设置仍可在新会话作为基线。
- 路由不按“模型名”猜档，能力表为空就不发参数，避免 text-only 端点 400。
- 只读并发批次即使多个工具失败，也只升一档。
- 升档只影响同一 turn 的后续模型轮；不会改写历史消息或重跑已执行工具。
- 路由状态保存在运行中的 loop 和 `sessions.effort_override`，不写入消息正文。

## 4. 验收

```bash
.venv/bin/python -m pytest \
  tests/test_reasoning.py tests/test_loop.py \
  tests/test_web_ide_sessions.py::test_session_effort_override -q
```

覆盖：简单/复杂分类、固定档不漂移、空能力不发 effort、工具失败升档、
会话 API 持久化与非法档拒绝。
