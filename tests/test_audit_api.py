"""`GET /api/audit` returns the redacted security trail without exposing its path."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

from spark import audit
from spark.web._httpbase import HandlerBase
from spark.web._handlers_audit import handle_audit_get


class FakeHandler:
    def __init__(self, path: str = "/api/audit") -> None:
        self.server = SimpleNamespace(state=SimpleNamespace(cfg=object()))
        self.path = path
        self.code: int | None = None
        self.body: Any = None

    def _json(self, code: int, body: Any) -> None:
        self.code = code
        self.body = body


def test_audit_endpoint_returns_enabled_items(tmp_path, monkeypatch) -> None:  # type: ignore[no-untyped-def]
    target = tmp_path / "audit.jsonl"
    monkeypatch.setenv("SPARK_AUDIT_LOG", str(target))
    audit.record("tool_denied", tool="run_shell", reason="blocked")
    handler = FakeHandler("/api/audit?limit=20")
    handle_audit_get(cast(HandlerBase, handler))
    assert handler.code == 200
    assert handler.body["ok"] is True
    assert handler.body["enabled"] is True
    assert handler.body["limit"] == 20
    assert handler.body["items"][-1]["kind"] == "tool_denied"
    assert "path" not in handler.body


def test_audit_endpoint_is_disabled_without_env(monkeypatch) -> None:
    monkeypatch.delenv("SPARK_AUDIT_LOG", raising=False)
    handler = FakeHandler()
    handle_audit_get(cast(HandlerBase, handler))
    assert handler.code == 200
    assert handler.body == {"ok": True, "enabled": False, "limit": 200, "items": []}


def test_audit_endpoint_rejects_bad_limit() -> None:
    handler = FakeHandler("/api/audit?limit=nope")
    handle_audit_get(cast(HandlerBase, handler))
    assert handler.code == 400
    assert handler.body["error"]["code"] == "invalid_limit"


def test_audit_endpoint_caps_limit() -> None:
    handler = FakeHandler("/api/audit?limit=99999")
    handle_audit_get(cast(HandlerBase, handler))
    assert handler.code == 200
    assert handler.body["limit"] == 1000
