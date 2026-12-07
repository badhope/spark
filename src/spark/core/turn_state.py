"""Serializable LangGraph turn state (single source of truth)."""

from __future__ import annotations

from typing import Any, TypedDict

from spark.models import ToolCall


class TurnState(TypedDict, total=False):
    """单次 turn 的可序列化轮次状态。

    只放控制流需要的轻量字段；不可序列化的协作者（provider/registry/store）
    全部经闭包绑定到节点，LangGraph 永远不尝试序列化它们。
    """

    rounds: int                    # 已完成的工具执行轮数
    tool_calls: list[ToolCall]     # 本轮 LLM 产出、待执行的调用
    verdicts: list[dict[str, Any]]  # approve 节点产出：逐 call 的执行判定
    assistant_text: str            # 本轮 LLM 可见文本：随 checkpoint 落盘，崩溃恢复不丢
    memory_block: str | None       # turn 开始时检索一次的记忆上下文
    error: str | None              # 非空 = 致命停止（turn_error 已发出）



# Compatibility alias for older imports/tests.
AgentTurnState = TurnState

__all__ = ["TurnState", "AgentTurnState"]
