"""Read-only audit trail endpoint used by the settings audit panel.

The audit log itself is optional (``SPARK_AUDIT_LOG``) and already redacted by
:mod:`spark.audit`; this handler never writes and never exposes the file path.
"""

from __future__ import annotations

from urllib.parse import parse_qs, urlparse

from spark import audit
from spark.web._httpbase import HandlerBase
from spark.web._routing import _route_state

_MAX_LIMIT = 1000


def handle_audit_get(handler: HandlerBase) -> None:
    state = _route_state(handler)
    if state is None:
        handler._json(503, {"ok": False, "error": {"code": "state_unavailable", "message": "web state is not ready"}})
        return
    raw_limit = (parse_qs(urlparse(handler.path).query).get("limit", ["200"])[0] or "").strip()
    try:
        limit = max(1, min(_MAX_LIMIT, int(raw_limit)))
    except ValueError:
        handler._json(400, {"ok": False, "error": {"code": "invalid_limit", "message": "limit must be an integer"}})
        return
    path = audit.audit_path()
    handler._json(
        200,
        {
            "ok": True,
            "enabled": path is not None,
            "limit": limit,
            # read_recent returns the newest entries in file order; the UI
            # reverses them for display without changing this contract.
            "items": audit.read_recent(limit=limit),
        },
    )


__all__ = ["handle_audit_get"]
