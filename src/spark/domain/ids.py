"""Opaque IDs shared by domain services.

The format is deliberately small and storage-neutral: callers must treat IDs
as opaque strings and never parse them.
"""

from __future__ import annotations

import secrets


def new_id(prefix: str = "") -> str:
    """Return a collision-resistant, URL-safe-enough opaque ID."""
    token = secrets.token_hex(8)
    return f"{prefix}{token}" if prefix else token


__all__ = ["new_id"]
