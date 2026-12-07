"""Stable ports for the application layer.

Ports contain protocols only; concrete adapters stay outside ``app`` and
``domain``. The legacy ``spark.adapters`` module remains the compatibility
surface for older capabilities.
"""

from __future__ import annotations

from .clock import Clock
from .events import EventSink
from .exec import ExecSandbox
from .index import IndexService
from .llm import LLMClient
from .mcp import McpGateway
from .patch import PatchApplier
from .storage import SessionRepository
from .tool import ToolExecutor

__all__ = [
    "Clock",
    "EventSink",
    "ExecSandbox",
    "IndexService",
    "LLMClient",
    "McpGateway",
    "PatchApplier",
    "SessionRepository",
    "ToolExecutor",
]
