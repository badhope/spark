"""Compatibility shell; implementation lives in spark.adapters.browser.base."""

from spark.adapters.browser import base as _impl

__all__ = [n for n in dir(_impl) if not n.startswith("_")]


def __getattr__(name: str):
    return getattr(_impl, name)
