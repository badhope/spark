"""Port: sandboxed filesystem/process boundary used by tools."""

from __future__ import annotations

from pathlib import Path
from typing import Protocol, runtime_checkable


@runtime_checkable
class ExecSandbox(Protocol):
    """The policy boundary tools must pass through.

    L4 tools may read/write paths and run commands, but only after this
    contract has resolved the path and checked the command. The concrete
    implementation can be the in-process ``WorkdirSandbox`` or a future
    Rust/Go executor without changing tool semantics.
    """

    root: Path
    sandbox_mode: str
    current_tool: str

    @property
    def shell_allowed(self) -> bool: ...

    @property
    def write_allowed(self) -> bool: ...

    @property
    def unrestricted(self) -> bool: ...

    @property
    def full_access(self) -> bool: ...

    def resolve(self, rel: str) -> Path: ...

    def check_shell(self, command: str, cwd: Path | None = None) -> str | None: ...

    def check_write_path(self, path: Path) -> str | None: ...

    def is_path_allowed(self, path: Path, *, for_ui: bool = False) -> bool: ...


__all__ = ["ExecSandbox"]
