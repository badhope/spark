"""`/api/hooks`：用户钩子的列表、增删改与静态干跑。"""

from __future__ import annotations

import json
import socket
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from spark.config import HookConfig, SparkConfig
from spark.store import SessionStore
from spark.web._handlers_hooks import handle_hooks, handle_hooks_get
from spark.web.server import build_web_server


class FakeHandler:
    def __init__(self, state: Any) -> None:
        self.server = SimpleNamespace(state=state)
        self.code: int | None = None
        self.body: Any = None

    def _json(self, code: int, body: Any) -> None:
        self.code = code
        self.body = body


class FakeState:
    def __init__(self, tmp_path: Path) -> None:
        self.workdir = tmp_path
        self.cfg = SparkConfig()
        self.session_id = "session-1"
        self.loop = SimpleNamespace(name="old-loop")
        self.settings_lock = threading.Lock()
        self.turn_lock = threading.Lock()
        self.busy = False
        self.rebuilds: list[str] = []

    def rebuild_loop(self, session_id: str | None = None) -> None:
        self.rebuilds.append(str(session_id or ""))
        self.loop = SimpleNamespace(name="new-loop")


def call(fn, state: FakeState, body: dict[str, Any] | None = None) -> tuple[int | None, Any]:
    handler = FakeHandler(state)
    if body is None:
        fn(handler)
    else:
        fn(handler, body)
    return handler.code, handler.body


@pytest.fixture()
def state(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> FakeState:
    import spark.web.server as server_module

    monkeypatch.setattr(server_module, "save_config", lambda cfg: None)
    return FakeState(tmp_path)


def test_get_lists_runtime_metadata_and_skipped_hook_issues(state: FakeState) -> None:
    state.cfg.hooks = [
        HookConfig(event="pre_tool", command="python3", args=["hook.py"], name="guard"),
        HookConfig(event="pre_tool", command="python3 && echo", name="unsafe"),
        HookConfig(event="not_an_event", command="python3", name="bad-event"),
    ]
    code, body = call(handle_hooks_get, state)
    assert code == 200
    assert [item["id"] for item in body["items"]] == ["hook-0", "hook-1", "hook-2"]
    assert body["events"][0] == "turn_start"
    assert "approval_needed" in body["notify_only"]
    assert body["items"][0]["runnable"] is True
    assert body["items"][1]["runnable"] is False
    assert "shell metacharacters" in body["items"][1]["issues"][0]
    assert body["items"][2]["runnable"] is False


def test_create_persists_and_rebuilds_loop(state: FakeState) -> None:
    code, body = call(
        handle_hooks,
        state,
        {
            "action": "create",
            "hook": {
                "event": "pre_tool",
                "command": "python3",
                "args": ["hook.py"],
                "name": "guard",
                "timeout_sec": 7,
                "on_deny": "warn",
            },
        },
    )
    assert code == 200
    assert body["ok"] is True
    assert body["data"]["items"][0]["id"] == "hook-0"
    assert state.cfg.hooks[0].command == "python3"
    assert state.cfg.hooks[0].on_deny == "warn"
    assert state.rebuilds == ["session-1"]


@pytest.mark.parametrize(
    ("hook", "needle"),
    [
        ({"event": "pre_tool", "command": "python3 && echo"}, "metacharacters"),
        ({"event": "pre_tool", "command": "python3", "args": ["a&b"]}, "metacharacters"),
        ({"event": "not_an_event", "command": "python3"}, "event"),
        ({"event": "pre_tool", "command": "  "}, "command"),
    ],
)
def test_create_rejects_runtime_skipped_hooks(
    state: FakeState, hook: dict[str, Any], needle: str
) -> None:
    code, body = call(handle_hooks, state, {"action": "create", "hook": hook})
    assert code == 400
    assert body["error"]["code"] == "invalid_hook"
    assert needle in body["error"]["message"]
    assert state.cfg.hooks == []


def test_update_is_partial_and_preserves_on_deny(state: FakeState) -> None:
    state.cfg.hooks = [
        HookConfig(
            event="pre_tool",
            command="old",
            args=["a"],
            name="keep",
            timeout_sec=9,
            on_deny="warn",
        )
    ]
    code, body = call(
        handle_hooks,
        state,
        {"action": "update", "id": "hook-0", "hook": {"command": "new"}},
    )
    assert code == 200
    assert state.cfg.hooks[0].command == "new"
    assert state.cfg.hooks[0].name == "keep"
    assert state.cfg.hooks[0].timeout_sec == 9
    assert state.cfg.hooks[0].on_deny == "warn"
    assert state.rebuilds == ["session-1"]


def test_update_without_changes_does_not_rebuild(state: FakeState) -> None:
    state.cfg.hooks = [HookConfig(event="pre_tool", command="python3")]
    code, body = call(
        handle_hooks,
        state,
        {"action": "update", "id": "hook-0", "hook": {"command": "python3"}},
    )
    assert code == 200 and body["ok"] is True
    assert state.rebuilds == []


def test_delete_by_position(state: FakeState) -> None:
    state.cfg.hooks = [
        HookConfig(event="pre_tool", command="one"),
        HookConfig(event="turn_end", command="two"),
    ]
    code, body = call(handle_hooks, state, {"action": "delete", "id": "hook-0"})
    assert code == 200
    assert [hook.command for hook in state.cfg.hooks] == ["two"]


def test_busy_returns_409_before_mutation(state: FakeState) -> None:
    state.busy = True
    code, body = call(
        handle_hooks, state, {"action": "create", "hook": {"event": "pre_tool", "command": "x"}}
    )
    assert code == 409
    assert body["error"]["code"] == "agent_busy"
    assert state.cfg.hooks == []


def test_save_failure_rolls_back_config_and_loop(
    state: FakeState, monkeypatch: pytest.MonkeyPatch
) -> None:
    import spark.web.server as server_module

    def fail_save(cfg: Any) -> None:
        raise RuntimeError("disk full")

    monkeypatch.setattr(server_module, "save_config", fail_save)
    old_loop = state.loop
    code, body = call(
        handle_hooks, state, {"action": "create", "hook": {"event": "pre_tool", "command": "x"}}
    )
    assert code == 500
    assert body["error"]["code"] == "save_failed"
    assert state.cfg.hooks == []
    assert state.loop is old_loop


def test_test_action_reports_argv_without_executing(state: FakeState) -> None:
    code, body = call(
        handle_hooks,
        state,
        {
            "action": "test",
            "hook": {"event": "approval_needed", "command": "python3", "args": ["hook.py"]},
        },
    )
    assert code == 200
    data = body["data"]
    assert data["valid"] is True
    assert data["notify_only"] is True
    assert data["blocking"] is False
    assert data["argv"] == ["python3", "hook.py"]
    assert data["executed"] is False


def test_test_action_reports_unsafe_draft_as_invalid(state: FakeState) -> None:
    code, body = call(
        handle_hooks,
        state,
        {"action": "test", "hook": {"event": "pre_tool", "command": "python3 && echo"}},
    )
    assert code == 200
    data = body["data"]
    assert data["valid"] is False
    assert data["would_run"] is False
    assert data["issues"]


def test_write_records_audit_without_command_arguments(
    state: FakeState, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from spark.audit import read_recent

    monkeypatch.setenv("SPARK_AUDIT_LOG", str(tmp_path / "audit.jsonl"))
    code, body = call(
        handle_hooks,
        state,
        {
            "action": "create",
            "hook": {"event": "pre_tool", "command": "python3", "args": ["secret-token"]},
        },
    )
    assert code == 200
    entries = [entry for entry in read_recent(20) if entry["kind"] == "hooks_changed"]
    assert entries
    entry = entries[0]
    assert entry["action"] == "create"
    assert entry["event"] == "pre_tool"
    assert entry["count"] == 1
    assert "command" not in entry
    assert "args" not in entry


def test_test_action_by_id_and_missing_id(state: FakeState) -> None:
    state.cfg.hooks = [HookConfig(event="turn_end", command="python3")]
    code, body = call(handle_hooks, state, {"action": "test", "id": "hook-0"})
    assert code == 200
    assert body["data"]["id"] == "hook-0"
    code, body = call(handle_hooks, state, {"action": "test", "id": "hook-9"})
    assert code == 404
    assert body["error"]["code"] == "hook_not_found"


def test_unknown_action_is_400(state: FakeState) -> None:
    code, body = call(handle_hooks, state, {"action": "nope"})
    assert code == 400
    assert body["error"]["code"] == "unknown_action"


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture()
def web(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    import spark.web.server as server_module

    monkeypatch.setattr(server_module, "save_config", lambda cfg: None)
    cfg = SparkConfig()
    cfg.provider.name = "mock"
    cfg.provider.model = "mock-model"
    cfg.agent.approval = "full-auto"
    store = SessionStore(tmp_path / "hooks-route.db")
    port = _free_port()
    server, state = build_web_server(
        workdir=tmp_path, cfg=cfg, store=store, host="127.0.0.1", port=port
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(base + "/api/status", timeout=2).read()
            break
        except (urllib.error.URLError, OSError):
            time.sleep(0.05)
    try:
        yield base, state
    finally:
        server.shutdown()
        server.server_close()
        store.close()


def _request(base: str, path: str, body: dict[str, Any] | None = None) -> tuple[int, dict[str, Any]]:
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(
        base + path,
        data=data,
        headers={"Content-Type": "application/json"} if data else {},
        method="POST" if data is not None else "GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return response.status, json.loads(response.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read().decode("utf-8", "replace"))


def test_hooks_route_crud_and_dry_run(web) -> None:
    base, state = web
    status, body = _request(base, "/api/hooks")
    assert status == 200 and body["items"] == []

    status, body = _request(
        base,
        "/api/hooks",
        {
            "action": "create",
            "hook": {
                "event": "pre_tool",
                "command": "python3",
                "args": ["hook.py"],
                "name": "guard",
            },
        },
    )
    assert status == 200 and body["ok"] is True
    assert [hook.command for hook in state.cfg.hooks] == ["python3"]
    hook_id = body["data"]["items"][0]["id"]

    status, body = _request(base, "/api/hooks", {"action": "test", "id": hook_id})
    assert status == 200
    assert body["data"]["executed"] is False
    assert body["data"]["argv"] == ["python3", "hook.py"]

    status, body = _request(base, "/api/hooks", {"action": "delete", "id": hook_id})
    assert status == 200 and state.cfg.hooks == []
