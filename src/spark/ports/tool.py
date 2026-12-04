"""Port: tool execution boundary."""

from __future__ import annotations

from typing import Any, Protocol, runtime_checkable

from spark.domain.models import ToolCallRef, ToolResult


@runtime_checkable
class ToolExecutor(Protocol):
    """Execute one tool call with an opaque application context."""

    def execute(self, call: ToolCallRef, ctx: Any) -> ToolResult: ...


__all__ = ["ToolExecutor"]
