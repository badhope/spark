"""Shared routing helpers — kept minimal to avoid circular imports between
``routes.py`` (Handler class) and ``_handlers.py`` (POST handler functions)."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler
from pathlib import Path
from typing import Any

_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


def resolve_workdir_image(workdir: Any, rel: str) -> Path | None:
    """只允许 <workdir>/.spark/images 下的图片；越界或非图片一律 None。"""
    if not rel:
        return None
    root = (Path(workdir) / ".spark" / "images").resolve()
    try:
        target = (Path(workdir) / rel).resolve()
        target.relative_to(root)
    except ValueError:
        return None
    if not target.is_file() or target.suffix.lower() not in _IMAGE_SUFFIXES:
        return None
    return target


def _route_state(handler: BaseHTTPRequestHandler) -> Any:
    """Retrieve SparkWebState from the server instance."""
    return getattr(handler.server, "state", None)
