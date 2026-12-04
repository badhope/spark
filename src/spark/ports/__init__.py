"""Stable ports for the application layer.

Ports contain protocols only; concrete adapters stay outside ``app`` and
``domain``. The legacy ``spark.adapters`` module remains the compatibility
surface for older capabilities.
"""

from __future__ import annotations

from .clock import Clock
from .events import EventSink
from .llm import LLMClient
from .storage import SessionRepository
from .tool import ToolExecutor

__all__ = ["Clock", "EventSink", "LLMClient", "SessionRepository", "ToolExecutor"]
