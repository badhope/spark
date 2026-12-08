"""Port: local code index used by context injection and semantic tools."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol, runtime_checkable


@runtime_checkable
class IndexService(Protocol):
    """A workspace-scoped index; implementations may be Python or Rust."""

    index_path: Path

    def refresh(self, *, force: bool = False) -> Any: ...

    def status(self) -> Any: ...

    def exists(self) -> bool: ...

    def search(self, query: str, top_k: int = 8) -> list[dict[str, Any]]: ...


__all__ = ["IndexService"]
