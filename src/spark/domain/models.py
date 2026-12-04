"""Small domain value objects used by the ports.

These are intentionally not the legacy ``spark.models`` pydantic models: the
new skeleton must stay independent while old code is migrated behind ports.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True, slots=True)
class SessionRef:
    id: str
    owner_id: str = "admin"
    workdir: str = ""


@dataclass(frozen=True, slots=True)
class ToolCallRef:
    id: str
    name: str
    arguments: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class ToolResult:
    call_id: str
    ok: bool
    content: str = ""
    error: str = ""
    data: Mapping[str, Any] = field(default_factory=dict)


__all__ = ["SessionRef", "ToolCallRef", "ToolResult"]
