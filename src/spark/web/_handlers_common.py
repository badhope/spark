"""POST handlers 共享助手（_save_config 等跨域复用的最小集合）。"""

from __future__ import annotations

import logging
from typing import Any


def _save_config(cfg) -> None:
    """Resolve save_config through the server module so that tests can
    monkeypatch ``spark.web.server.save_config`` and intercept calls."""
    import importlib

    importlib.import_module("spark.web.server").save_config(cfg)


def audit_event(kind: str, **fields: Any) -> None:
    """Write the audit stream without ever failing the request."""
    try:
        from spark import audit

        audit.record(kind, **fields)
    except Exception:  # noqa: BLE001 - audit must never break the request
        logging.getLogger(__name__).debug("audit write failed", exc_info=True)
