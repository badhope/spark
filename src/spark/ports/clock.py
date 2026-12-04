"""Port: monotonic clock, injectable for tests."""

from __future__ import annotations

from typing import Protocol, runtime_checkable


@runtime_checkable
class Clock(Protocol):
    def now(self) -> float: ...


__all__ = ["Clock"]
