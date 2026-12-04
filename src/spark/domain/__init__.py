"""Domain layer: value objects and errors, with no outer-layer dependencies."""

from __future__ import annotations

from .errors import ConflictError, DomainError, NotFoundError, ValidationError
from .events import Event
from .ids import new_id
from .models import SessionRef, ToolCallRef, ToolResult

__all__ = [
    "ConflictError",
    "DomainError",
    "Event",
    "NotFoundError",
    "SessionRef",
    "ToolCallRef",
    "ToolResult",
    "ValidationError",
    "new_id",
]
