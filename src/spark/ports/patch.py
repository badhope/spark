"""Port: apply a SEARCH/REPLACE or whole-file edit behind one contract."""

from __future__ import annotations

from typing import Any, Mapping, Protocol, runtime_checkable

from spark.ports.exec import ExecSandbox


@runtime_checkable
class PatchApplier(Protocol):
    """Preview and apply patches without tools owning edit semantics."""

    def apply(self, sandbox: ExecSandbox, arguments: Mapping[str, Any]) -> Any: ...

    def diff(self, sandbox: ExecSandbox, path: str, content: str) -> str: ...


__all__ = ["PatchApplier"]
