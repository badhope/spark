"""Session application service (port-driven)."""

from __future__ import annotations

from spark.domain.errors import NotFoundError
from spark.domain.ids import new_id
from spark.domain.models import SessionRef
from spark.ports.storage import SessionRepository


class SessionService:
    """Create and query sessions through an injected repository."""

    def __init__(self, repo: SessionRepository) -> None:
        self.repo = repo

    def create(self, *, owner_id: str = "admin", workdir: str = "") -> SessionRef:
        session = SessionRef(id=new_id("s_"), owner_id=owner_id, workdir=workdir)
        return self.repo.save(session)

    def get(self, session_id: str) -> SessionRef:
        session = self.repo.get(session_id)
        if session is None:
            raise NotFoundError(f"session not found: {session_id}")
        return session

    def list(self, owner_id: str | None = None) -> list[SessionRef]:
        return self.repo.list(owner_id)


__all__ = ["SessionService"]
