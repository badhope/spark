"""Port: session persistence."""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from spark.domain.models import SessionRef


@runtime_checkable
class SessionRepository(Protocol):
    """The small session contract needed by application services."""

    def get(self, session_id: str) -> SessionRef | None: ...

    def save(self, session: SessionRef) -> SessionRef: ...

    def list(self, owner_id: str | None = None) -> list[SessionRef]: ...


__all__ = ["SessionRepository"]
