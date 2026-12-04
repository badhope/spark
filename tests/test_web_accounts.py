from __future__ import annotations

import json
import socket
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from spark.config import SparkConfig
from spark.store import SessionStore
from spark.web.accounts import AccountError, AccountStore, verify_password
from spark.web.server import build_web_server


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _request(
    base: str,
    path: str,
    *,
    method: str = "GET",
    body: dict | None = None,
    cookie: str = "",
    csrf: str = "",
    host: str = "spark.badhope.top",
) -> tuple[int, dict, str]:
    headers = {"Host": host} if host else {}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if cookie:
        headers["Cookie"] = cookie
    if csrf:
        headers["X-Spark-CSRF"] = csrf
    data = json.dumps(body).encode() if body is not None else None
    request = urllib.request.Request(base + path, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            return (
                response.status,
                json.loads(response.read().decode("utf-8") or "{}"),
                response.headers.get("Set-Cookie", ""),
            )
    except urllib.error.HTTPError as exc:
        return (
            exc.code,
            json.loads(exc.read().decode("utf-8") or "{}"),
            exc.headers.get("Set-Cookie", ""),
        )


def _cookie(set_cookie: str) -> str:
    return set_cookie.split(";", 1)[0]


@pytest.fixture()
def accounts_web(tmp_path: Path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("SPARK_HOME", str(home))
    monkeypatch.setenv("SPARK_AUTH_ENABLED", "1")
    monkeypatch.setenv("SPARK_ADMIN_USER", "boss")
    monkeypatch.setenv("SPARK_ADMIN_PASSWORD", "boss-password-123")
    import spark.web.server as server_module

    monkeypatch.setattr(server_module, "save_config", lambda cfg: None)
    cfg = SparkConfig()
    cfg.provider.name = "mock"
    cfg.provider.model = "mock-model"
    cfg.agent.approval = "full-auto"
    store = SessionStore(tmp_path / "accounts.db")
    server, state = build_web_server(
        workdir=tmp_path / "ws",
        cfg=cfg,
        store=store,
        host="127.0.0.1",
        port=_free_port(),
        public_url="https://spark.badhope.top",
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(base + "/api/auth/me", timeout=2).read()
            break
        except (urllib.error.URLError, OSError):
            time.sleep(0.05)
    try:
        yield base, state, tmp_path
    finally:
        server.shutdown()
        server.server_close()
        state.close()
        store.close()


def test_account_store_password_and_session_lifecycle(tmp_path: Path):
    store = AccountStore(tmp_path / "auth.db")
    admin = store.ensure_admin("boss", "boss-password-123")
    assert admin is not None and admin.role == "admin"
    stored = store._conn.execute("SELECT password_hash FROM users").fetchone()[0]
    assert verify_password("boss-password-123", stored)
    assert not verify_password("wrong", stored)

    member = store.create_user("alice", "member-password-123")
    token, session = store.create_session(member)
    assert session.csrf
    assert store.resolve_session(token).user.username == "alice"
    store.revoke_session(token)
    assert store.resolve_session(token) is None

    with pytest.raises(AccountError) as exc:
        store.authenticate("alice", "wrong")
    assert exc.value.code == "bad_credentials"


def test_login_limit_uses_proxy_client_ip():
    from spark.web._handlers_auth import _client_key

    class Req:
        def __init__(self, peer, real):
            self.client_address = (peer, 0)
            self.headers = {"X-Real-IP": real}

    # Docker bridge peer is Caddy; the real client must win.
    assert _client_key(Req("172.17.0.1", "203.0.113.9")) == "203.0.113.9"
    # A direct untrusted peer cannot spoof the header.
    assert _client_key(Req("198.51.100.7", "203.0.113.9")) == "198.51.100.7"


def test_public_login_and_member_scope(accounts_web):
    base, state, _tmp = accounts_web
    status, body, _ = _request(base, "/api/auth/me")
    assert status == 200 and body["authenticated"] is False
    assert _request(base, "/api/status")[0] == 401

    status, admin, set_cookie = _request(
        base,
        "/api/auth/login",
        method="POST",
        body={"username": "boss", "password": "boss-password-123"},
    )
    assert status == 200 and admin["role"] == "admin"
    admin_cookie, admin_csrf = _cookie(set_cookie), admin["csrf"]
    status, admin_status, _ = _request(base, "/api/status", cookie=admin_cookie)
    assert status == 200 and admin_status["role"] == "admin"
    admin_session = admin_status["session_id"]

    status, member, member_cookie_header = _request(
        base,
        "/api/admin/users",
        method="POST",
        body={"action": "create", "username": "alice", "password": "member-password-123", "role": "member"},
        cookie=admin_cookie,
        csrf=admin_csrf,
    )
    assert status == 200 and member["user"]["role"] == "member"

    status, login, set_cookie = _request(
        base,
        "/api/auth/login",
        method="POST",
        body={"username": "alice", "password": "member-password-123"},
    )
    assert status == 200 and login["role"] == "member"
    member_cookie, member_csrf = _cookie(set_cookie), login["csrf"]

    status, member_status, _ = _request(base, "/api/status", cookie=member_cookie)
    assert status == 200 and member_status["role"] == "member"
    assert "workdir" not in member_status and "provider" not in member_status
    assert "mcp_servers" not in member_status

    assert _request(base, "/api/config", cookie=member_cookie)[0] == 403
    assert _request(base, "/api/fs/tree", cookie=member_cookie)[0] == 403
    assert _request(base, "/api/browser/state", cookie=member_cookie)[0] == 403
    assert _request(base, "/api/shell", method="POST", body={}, cookie=member_cookie, csrf=member_csrf)[0] == 403
    assert _request(
        base,
        "/api/settings",
        method="POST",
        body={"x": 1},
        cookie=member_cookie,
        csrf=member_csrf,
    )[0] == 403

    # CSRF is mandatory for cookie mutations.
    assert _request(
        base,
        "/api/sessions/new",
        method="POST",
        body={},
        cookie=member_cookie,
        csrf="",
    )[0] == 403

    status, created, _ = _request(
        base, "/api/sessions/new", method="POST", body={}, cookie=member_cookie, csrf=member_csrf
    )
    assert status == 200
    member_session = created["status"]["session_id"]
    runtime = state.runtime_for(member_session)
    assert runtime is not None and runtime.role == "member"
    assert runtime.loop is not None
    assert runtime.loop.registry.schemas() == []
    assert runtime.loop.cfg.agent.chat_only is True
    # The IDE-only isolated session path must never build an admin tool surface
    # for a member; it is administrator-only.
    assert _request(
        base,
        "/api/sessions/new",
        method="POST",
        body={"isolated": True},
        cookie=member_cookie,
        csrf=member_csrf,
    )[0] == 403
    from spark.core.context import system_prompt

    member_prompt = system_prompt(state.workdir, runtime.loop.cfg)
    assert "纯对话助手" in member_prompt
    assert "Workdir:" not in member_prompt and "Detected environment" not in member_prompt

    # A restart reuses the latest admin-owned session. The member session is
    # newer in the global table, but the admin pointer must never adopt it.
    state.rebuild_loop(reuse_latest=True)
    assert state.session_id == admin_session
    assert state.owner_session_id("admin") == admin_session

    status, chat, _ = _request(
        base,
        "/api/chat",
        method="POST",
        body={"prompt": "你好，做个简单自我介绍", "session_id": member_session},
        cookie=member_cookie,
        csrf=member_csrf,
    )
    assert status == 200
    assert isinstance(chat.get("events"), list)

    status, member_sessions, _ = _request(base, "/api/sessions", cookie=member_cookie)
    assert status == 200
    member_ids = {row["id"] for row in member_sessions["sessions"]}
    assert member_session in member_ids
    assert all(row["workdir"] == "" for row in member_sessions["sessions"])

    status, admin_sessions, _ = _request(base, "/api/sessions", cookie=admin_cookie)
    assert status == 200
    assert member_session not in [row["id"] for row in admin_sessions["sessions"]]

    # Admin still has the full surface.
    assert _request(base, "/api/config", cookie=admin_cookie)[0] == 200
    assert _request(base, "/api/workbench", cookie=admin_cookie)[0] == 200

    # Logout revokes the server-side token immediately.
    assert _request(
        base, "/api/auth/logout", method="POST", body={}, cookie=member_cookie, csrf=member_csrf
    )[0] == 200
    assert _request(base, "/api/status", cookie=member_cookie)[0] == 401


def test_legacy_single_user_mode_stays_local_admin(tmp_path: Path, monkeypatch):
    home = tmp_path / "home"
    monkeypatch.setenv("SPARK_HOME", str(home))
    monkeypatch.delenv("SPARK_AUTH_ENABLED", raising=False)
    import spark.web.server as server_module

    monkeypatch.setattr(server_module, "save_config", lambda cfg: None)
    cfg = SparkConfig()
    cfg.provider.name = "mock"
    cfg.provider.model = "mock-model"
    store = SessionStore(tmp_path / "legacy.db")
    server, state = build_web_server(
        workdir=tmp_path / "ws", cfg=cfg, store=store, host="127.0.0.1", port=_free_port()
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_port}"
    for _ in range(100):
        try:
            urllib.request.urlopen(base + "/api/auth/me", timeout=2).read()
            break
        except (urllib.error.URLError, OSError):
            time.sleep(0.05)
    try:
        status, me, _ = _request(base, "/api/auth/me", host="")
        assert status == 200 and me["authenticated"] is True and me["role"] == "admin"
        assert _request(base, "/api/status", host="")[0] == 200
    finally:
        server.shutdown()
        server.server_close()
        state.close()
        store.close()
