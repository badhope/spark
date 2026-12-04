"""Stable SDK for Spark plugins.

Plugins may import only this module plus the Python standard library. Do not
import ``spark`` internals: paths and signatures are not a public contract.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from spark.domain import (
    ConflictError,
    DomainError,
    Event,
    NotFoundError,
    SessionRef,
    ToolCallRef,
    ToolResult,
    ValidationError,
    new_id,
)
from spark.ports import (
    Clock,
    EventSink,
    LLMClient,
    SessionRepository,
    ToolExecutor,
)

PLUGIN_API_VERSION = "1"


@dataclass(frozen=True)
class PluginRequest:
    """One tool invocation decoded from stdin."""

    tool: str = ""
    arguments: dict[str, Any] = field(default_factory=dict)


def read_request() -> PluginRequest:
    """Read a tool invocation; empty stdin yields an empty request."""
    import json
    import sys

    raw = sys.stdin.read().strip()
    if not raw:
        return PluginRequest()
    body = json.loads(raw)
    if not isinstance(body, dict):
        raise ValueError("plugin request must be a JSON object")
    arguments = body.get("arguments") or {}
    if not isinstance(arguments, dict):
        raise ValueError("plugin request arguments must be an object")
    return PluginRequest(str(body.get("tool") or ""), dict(arguments))


def write_result(result: ToolResult) -> None:
    """Write the tool result in the protocol Spark expects."""
    import json
    import sys

    payload: dict[str, Any] = {}
    if result.content:
        payload["output"] = result.content
    if result.error:
        payload["error"] = result.error
    if result.data:
        payload.update(result.data)
    sys.stdout.write(json.dumps({"ok": result.ok, "payload": payload}, ensure_ascii=False))
    sys.stdout.write("\n")


__all__ = [
    "ConflictError",
    "Clock",
    "DomainError",
    "Event",
    "EventSink",
    "LLMClient",
    "NotFoundError",
    "PLUGIN_API_VERSION",
    "PluginRequest",
    "SessionRef",
    "SessionRepository",
    "ToolCallRef",
    "ToolExecutor",
    "ToolResult",
    "ValidationError",
    "new_id",
    "read_request",
    "write_result",
]
