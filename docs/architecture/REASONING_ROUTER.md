# M4 推理路由与会话覆盖

> M1 定义模型支持哪些 effort 档；M4 决定这一次到底用哪一档。
> 路由本身不新增模型目录，也不改变 Provider 协议：每轮只重写
> `provider.stream(..., effort=...)` 的入参。

## 1. 决策顺序

1. **会话覆盖**：`sessions.effort_override`。
   - `low/medium/high`：用户锁定，本轮不再自动升降；
   - `""`：跟随全局基线并自动路由；API 收到 `auto` 会归一化成空值，
     不把两个同义状态存进数据库。
2. **全局基线**：`agent.effort`（设置页的低/中/高）。
3. **续跑继承**（仅自动模式）：短续跑（“继续 / 接着 / 修复它 / go on”）
   直接沿用上一轮实际 effort，避免长任务在“继续”时被降回低档。
4. **任务分类**（仅自动模式）：
   - 问候、单行问答、无代码痕迹的短请求 → 基线降一档；
   - 出现两个以上硬信号（重构/修复/迁移/并发/traceback/pytest/文件路径/长文）
     → 基线升一档；
   - 其余保持基线。
5. **失败升档**（仅自动模式）：连续两轮工具结果出现 `ok=false`，下一轮升一档，
   封顶 `high`；中间任一轮成功会清零连续失败计数。单次失败不升档，避免
   “缺一个文件就切到最贵档”。下一 turn（非续跑）重新按新输入分类，自然降档。
6. **来源记录**：首轮记录 `fixed / continuation / greeting / simple / task / complex`；
   连续失败升档成功后记录 `failure`。它只用于状态和回执展示，不参与路由判断。
7. **能力归一化**：最终档位仍交给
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
- `web/_handlers_sessions.py`：`POST /api/sessions/effort`，忙时 409；这是会话聊天偏好，
  远程设备可写，不依赖设置写权限；member 仍按 chat-only 面隐藏入口。
- `web/state_parts/status.py`：`effort_base` / `effort_mode` / `last_effort` /
  `last_effort_reason`；逐轮 `TurnMetrics.provider_runs` 记录每轮实际 effort
  与来源，`token_usage.effort` / `effort_reason` 持久化到每次调用，刷新后模型回执
  仍能显示强度与原因。
- `web/src/components/EffortPicker.tsx`：Composer 内的会话级选择器；模型不声明
  reasoning levels 时不显示。面板顶部显示全局基线、上一轮实际档位和来源，移动端
  上移 6rem，避免被 Composer 遮挡。

## 3. 边界

- 会话固定档优先于任务分类和失败升档；全局设置仍可在新会话作为基线。
- 短续跑只继承上一轮的实际档；新任务（包括“你好”这类短句）仍重新分类。
- 路由不按“模型名”猜档，能力表为空就不发参数，避免 text-only 端点 400。
- 只读并发批次即使多个工具失败，也只升一档。
- 升档只影响同一 turn 的后续模型轮；不会改写历史消息或重跑已执行工具。
- 连续失败按“轮”计数：同一轮并行只读批次里多个失败也只算一次。
- 路由状态保存在运行中的 loop、`sessions.effort_override` 和 `token_usage.effort_reason`，
  不写入消息正文。

## 4. 验收

```bash
.venv/bin/python -m pytest \
  tests/test_reasoning.py tests/test_loop.py \
  tests/test_turn_metrics.py tests/test_model_runtime_receipts.py \
  tests/test_web_ide_sessions.py::test_session_effort_override \
  tests/test_device_admin.py tests/test_prompt_tool_http_e2e.py -q
```

覆盖：简单/复杂分类、续跑继承、固定档不漂移、空能力不发 effort、连续失败升档、
会话 API 持久化与非法档拒绝。
