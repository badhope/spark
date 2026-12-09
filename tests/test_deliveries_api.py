"""HTTP surface for the delivery ledger: list, export and status updates."""

from __future__ import annotations

import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any, cast

from spark.config import SparkConfig
from spark.store import SessionStore
from spark.web._handlers_workbench import (
    handle_deliveries_get,
    handle_delivery_export,
    handle_delivery_update,
)
from spark.web._httpbase import HandlerBase


class FakeHandler:
    def __init__(self, store: SessionStore, workdir: Path, path: str = "/api/deliveries", session_id: str = "sid") -> None:
        self.server = SimpleNamespace(
            state=SimpleNamespace(store=store, workdir=workdir, session_id=session_id, cfg=SparkConfig())
        )
        self.path = path
        self.code: int | None = None
        self.body: Any = None

    def _json(self, code: int, body: Any) -> None:
        self.code = code
        self.body = body


def _delivery(delivery_id: str, workdir: Path, status: str = "review") -> dict[str, Any]:
    return {
        "id": delivery_id,
        "session_id": "sid",
        "task_id": "task-1",
        "title": f"Delivery {delivery_id}",
        "status": status,
        "summary": "done",
        "workdir": str(workdir),
        "files": [{"code": "M", "path": "src/app.py"}],
        "tests": [{"command": "pytest -q", "ok": True, "returncode": 0}],
        "approvals": [{"tool": "run_tests", "action": "allow"}],
        "cost": {"calls": 3, "cost_usd": 0.0},
        "diff_summary": {"repo": True, "branch": "main", "status_count": 1},
        "checkpoint_id": "cp-1",
        "metrics": {"turns": 2},
        "privacy": {"mode": "local", "provider": "mock", "model": "mock"},
        "created_at": time.time() + (1 if delivery_id.endswith("new") else 0),
    }


def test_deliveries_list_is_scoped_to_the_workbench(tmp_path: Path) -> None:
    store = SessionStore(tmp_path / "sessions.db")
    other = tmp_path / "other"
    other.mkdir()
    old = store.save_delivery(_delivery("old", tmp_path))
    store.save_delivery(_delivery("new", tmp_path))
    store.save_delivery(_delivery("elsewhere", other))

    handler = FakeHandler(store, tmp_path)
    handle_deliveries_get(cast(HandlerBase, handler))
    assert handler.code == 200
    assert handler.body["session_id"] == "sid"
    assert [row["id"] for row in handler.body["deliveries"]] == ["new", "old"]
    assert old["title"] == "Delivery old"


def test_delivery_list_preserves_numeric_checkpoint_id(tmp_path: Path) -> None:
    store = SessionStore(tmp_path / "sessions.db")
    row = _delivery("numeric-checkpoint", tmp_path)
    row["checkpoint_id"] = 7
    saved = store.save_delivery(row)
    assert saved["checkpoint_id"] == 7

    handler = FakeHandler(store, tmp_path)
    handle_deliveries_get(cast(HandlerBase, handler))
    assert handler.code == 200
    assert handler.body["deliveries"][0]["checkpoint_id"] == 7


def test_delivery_export_returns_markdown_and_404s(tmp_path: Path) -> None:
    store = SessionStore(tmp_path / "sessions.db")
    store.save_delivery(_delivery("one", tmp_path))
    handler = FakeHandler(store, tmp_path, "/api/deliveries/export?id=one")
    handle_delivery_export(cast(HandlerBase, handler))
    assert handler.code == 200
    assert handler.body["delivery"]["id"] == "one"
    assert "## 变更文件" in handler.body["markdown"]
    assert "- `M` src/app.py" in handler.body["markdown"]

    missing = FakeHandler(store, tmp_path, "/api/deliveries/export?id=missing")
    handle_delivery_export(cast(HandlerBase, missing))
    assert missing.code == 404


def test_delivery_status_update_keeps_evidence(tmp_path: Path) -> None:
    store = SessionStore(tmp_path / "sessions.db")
    row = store.save_delivery(_delivery("one", tmp_path))
    handler = FakeHandler(store, tmp_path)
    handle_delivery_update(cast(HandlerBase, handler), {"id": "one", "status": "accepted"})
    assert handler.code == 200
    saved = store.get_delivery("one")
    assert saved is not None
    assert saved["status"] == "accepted"
    assert saved["files"] == row["files"]
    assert saved["tests"] == row["tests"]

    bad = FakeHandler(store, tmp_path)
    handle_delivery_update(cast(HandlerBase, bad), {"id": "one", "status": "done"})
    assert bad.code == 400

    missing = FakeHandler(store, tmp_path)
    handle_delivery_update(cast(HandlerBase, missing), {"id": "missing", "status": "accepted"})
    assert missing.code == 404
