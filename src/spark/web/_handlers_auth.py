"""Account login and administrator user-management endpoints."""

from __future__ import annotations

import ipaddress
import logging
import time
from typing import Any

from spark.web._httpbase import HandlerBase
from spark.web._routing import _route_state
from spark.web.accounts import (
    COOKIE_NAME,
    AccountError,
    AuthUser,
    parse_cookie,
)

logger = logging.getLogger(__name__)


def _accounts(handler: HandlerBase):
    state = _route_state(handler)
    accounts = getattr(state, "accounts", None)
    if accounts is None or not getattr(state, "auth_enabled", False):
        handler._json(404, {"error": "accounts are not enabled"})
        return None
    return accounts


def _secure_cookie(handler: HandlerBase) -> bool:
    proto = (handler.headers.get("X-Forwarded-Proto") or "").strip().lower()
    if proto:
        return proto == "https"
    state = _route_state(handler)
    public = str(getattr(getattr(state, "remote_access", None), "public_url", "") or "")
    return public.startswith("https://")


def _cookie_header(token: str, max_age: int, *, secure: bool) -> str:
    parts = [
        f"{COOKIE_NAME}={token}",
        "Path=/",
        "HttpOnly",
        "SameSite=Lax",
        f"Max-Age={max(0, int(max_age))}",
    ]
    if secure:
        parts.append("Secure")
    return "; ".join(parts)


def _set_cookie(handler: HandlerBase, token: str, max_age: int) -> None:
    handler._extra_headers["Set-Cookie"] = _cookie_header(
        token, max_age, secure=_secure_cookie(handler)
    )


def _clear_cookie(handler: HandlerBase) -> None:
    handler._extra_headers["Set-Cookie"] = _cookie_header(
        "", 0, secure=_secure_cookie(handler)
    )


def _trusted_proxy_peer(peer: str) -> bool:
    """Trust Caddy's client-IP headers only from loopback/private peers.

    The container sees Caddy as the Docker bridge gateway rather than 127.0.0.1,
    so a literal loopback check made every public login share one rate-limit
    bucket. The published port is bound to host loopback and Caddy is the only
    caller on that bridge, hence private peers are trusted here.
    """
    if peer == "localhost":
        return True
    try:
        addr = ipaddress.ip_address(peer.split("%", 1)[0])
    except ValueError:
        return False
    if addr.is_loopback or addr.is_link_local:
        return True
    return any(
        addr in ipaddress.ip_network(cidr)
        for cidr in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")
    )


def _client_key(handler: HandlerBase) -> str:
    peer = (handler.client_address[0] if handler.client_address else "") or ""
    if _trusted_proxy_peer(peer):
        real = (handler.headers.get("X-Real-IP") or "").strip()
        if real:
            return real[:64]
        forwarded = (handler.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
        if forwarded:
            return forwarded[:64]
    return peer[:64]


def _principal(handler: HandlerBase) -> dict[str, Any] | None:
    """Resolve the request's account principal, if any.

    Local loopback control remains a break-glass administrator so the desktop
    app keeps working; public requests must present an account cookie (or a
    paired-device token for the legacy remote path).
    """
    cached = getattr(handler, "_account_principal", "__missing__")
    if cached != "__missing__":
        return cached if cached is None or isinstance(cached, dict) else None
    state = _route_state(handler)
    if not getattr(state, "auth_enabled", False) or getattr(state, "accounts", None) is None:
        handler._account_principal = None
        return None
    if getattr(handler, "_is_loopback", lambda: False)() and not getattr(
        handler, "_is_public_request", lambda: False
    )() and not getattr(handler, "_is_relayed", lambda: False)():
        principal = {
            "user": {"id": 0, "username": "local", "role": "admin", "disabled": False},
            "role": "admin",
            "owner_id": "admin",
            "csrf": "",
            "source": "local",
        }
        handler._account_principal = principal
        return principal
    token = parse_cookie(handler.headers.get("Cookie") or "")
    session = state.accounts.resolve_session(token) if token else None
    if session is None:
        handler._account_principal = None
        return None
    principal = {
        "user": session.user.public(),
        "role": session.user.role,
        "owner_id": session.user.owner_id,
        "csrf": session.csrf,
        "source": "cookie",
        "expires_at": session.expires_at,
    }
    handler._account_principal = principal
    return principal


def auth_principal(handler: HandlerBase) -> dict[str, Any] | None:
    return _principal(handler)


def auth_user(handler: HandlerBase) -> AuthUser | None:
    principal = _principal(handler)
    if principal is None:
        return None
    user = principal.get("user") or {}
    return AuthUser(
        id=int(user.get("id") or 0),
        username=str(user.get("username") or ""),
        role=str(user.get("role") or "member"),
        disabled=bool(user.get("disabled")),
    )


def require_admin(handler: HandlerBase) -> bool:
    principal = _principal(handler)
    if principal is None:
        # Legacy single-user mode has no account row; loopback control is the
        # administrator. This path is never reachable through a public origin.
        role = getattr(handler, "_auth_role", lambda: None)()
        if role in {"control", "admin"}:
            return True
        handler._json(401, {"error": "authentication required"})
        return False
    if principal.get("role") not in {"admin"}:
        handler._json(403, {"error": "administrator permission required"})
        return False
    return True


def handle_auth_me(handler: HandlerBase) -> None:
    state = _route_state(handler)
    principal = _principal(handler)
    if principal is None:
        role = getattr(handler, "_auth_role", lambda: None)()
        if role in {"device", "device_admin"}:
            # A paired device token is a valid Web credential even when accounts
            # are enabled. It never becomes an account principal: the backend
            # still keeps device-token write restrictions, while the UI only
            # needs a member-level shell to run chat, approvals and file reads.
            handler._json(
                200,
                {
                    "authenticated": True,
                    "auth_enabled": bool(getattr(state, "auth_enabled", False)),
                    "user": {
                        "id": 0,
                        "username": "remote-device",
                        "role": "member",
                        "disabled": False,
                    },
                    "role": "member",
                    "csrf": "",
                    "source": "device",
                },
            )
            return
        if role == "control" and not getattr(state, "auth_enabled", False):
            # Legacy single-user mode: loopback control is the implicit admin.
            principal = {
                "user": {"id": 0, "username": "local", "role": "admin", "disabled": False},
                "role": "admin",
                "owner_id": "admin",
                "csrf": "",
                "source": "local",
            }
    if principal is None:
        handler._json(
            200,
            {
                "authenticated": False,
                "auth_enabled": bool(getattr(state, "auth_enabled", False)),
            },
        )
        return
    handler._json(
        200,
        {
            "authenticated": True,
            "auth_enabled": bool(getattr(state, "auth_enabled", False)),
            "user": principal.get("user"),
            "role": principal.get("role"),
            "csrf": principal.get("csrf") or "",
            "source": principal.get("source"),
        },
    )


def handle_auth_login(handler: HandlerBase, body: dict[str, Any]) -> None:
    accounts = _accounts(handler)
    if accounts is None:
        return
    username = str(body.get("username") or "").strip()
    password = str(body.get("password") or "")
    if not username or not password:
        handler._json(400, {"error": "username and password required"})
        return
    try:
        user = accounts.authenticate(username, password, client_key=_client_key(handler))
    except AccountError as exc:
        status = getattr(exc, "status", 401)
        handler._json(status, {"error": str(exc), "code": exc.code})
        return
    # Rotate any cookie presented by the login request: a successful login
    # must not leave an older session token alive in the same browser.
    previous = parse_cookie(handler.headers.get("Cookie") or "")
    if previous:
        accounts.revoke_session(previous)
    token, session = accounts.create_session(
        user,
        ip=_client_key(handler),
        user_agent=handler.headers.get("User-Agent") or "",
    )
    max_age = max(0, int(session.expires_at - int(time.time())))
    _set_cookie(handler, token, max_age)
    logger.info("account login: %s (%s)", user.username, user.role)
    handler._json(
        200,
        {
            "authenticated": True,
            "user": user.public(),
            "role": user.role,
            "csrf": session.csrf,
            "expires_at": session.expires_at,
        },
    )


def handle_auth_logout(handler: HandlerBase, body: dict[str, Any]) -> None:
    accounts = _accounts(handler)
    if accounts is None:
        return
    token = parse_cookie(handler.headers.get("Cookie") or "")
    if token:
        accounts.revoke_session(token)
    _clear_cookie(handler)
    handler._json(200, {"ok": True})


def handle_auth_change_password(handler: HandlerBase, body: dict[str, Any]) -> None:
    accounts = _accounts(handler)
    if accounts is None:
        return
    user = auth_user(handler)
    if user is None or user.id <= 0:
        handler._json(401, {"error": "account session required"})
        return
    old = str(body.get("old_password") or "")
    new = str(body.get("new_password") or "")
    try:
        accounts.change_password(user.id, old, new)
    except AccountError as exc:
        handler._json(exc.status, {"error": str(exc), "code": exc.code})
        return
    handler._json(200, {"ok": True})


def handle_admin_users(handler: HandlerBase) -> None:
    if not require_admin(handler):
        return
    accounts = _accounts(handler)
    if accounts is None:
        return
    handler._json(
        200,
        {
            "users": [user.public() for user in accounts.list_users()],
            "me": me.public() if (me := auth_user(handler)) is not None else None,
        },
    )


def handle_admin_users_action(handler: HandlerBase, body: dict[str, Any]) -> None:
    if not require_admin(handler):
        return
    accounts = _accounts(handler)
    if accounts is None:
        return
    action = str(body.get("action") or "").strip()
    try:
        if action == "create":
            user = accounts.create_user(
                str(body.get("username") or ""),
                str(body.get("password") or ""),
                role=str(body.get("role") or "member"),
            )
            handler._json(200, {"ok": True, "user": user.public()})
            return
        user_id = int(body.get("user_id") or 0)
        if user_id <= 0:
            handler._json(400, {"error": "user_id required"})
            return
        if action == "disable":
            user = accounts.set_disabled(user_id, bool(body.get("disabled", True)))
            handler._json(200, {"ok": True, "user": user.public()})
            return
        if action == "reset_password":
            accounts.reset_password(user_id, str(body.get("password") or ""))
            handler._json(200, {"ok": True})
            return
        handler._json(400, {"error": "unknown action"})
    except AccountError as exc:
        handler._json(exc.status, {"error": str(exc), "code": exc.code})
