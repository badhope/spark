"""Built-in tools package.

Registry exports are resolved lazily so importing a tool submodule does not
eagerly import the registry (which itself imports tool submodules).
"""

from typing import Any

_EXPORTS = ("ToolContext", "ToolRegistry")


def __getattr__(name: str) -> Any:
    if name in _EXPORTS:
        from spark.tools import registry

        return getattr(registry, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = list(_EXPORTS)
