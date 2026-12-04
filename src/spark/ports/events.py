"""Port: event delivery."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from spark.domain.events import Event


@runtime_checkable
class EventSink(Protocol):
    """Deliver a domain event to an external surface."""

    def emit(self, event: Event) -> None: ...


__all__ = ["EventSink"]
