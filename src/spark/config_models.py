"""Compatibility re-export; implementation lives in spark.platform.config."""

from spark.platform.config import models as _impl

__all__ = [name for name in dir(_impl) if not name.startswith("__")]


def __getattr__(name: str):
    return getattr(_impl, name)
