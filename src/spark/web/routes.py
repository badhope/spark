"""HTTP Handler class + route dispatch.  Kept thin: all business logic lives
in ``spark.web._handlers`` as standalone ``(handler, body) -> None`` functions.

The Handler class is responsible for:

* HTTP plumbing (reading request bodies, writing JSON responses)
* Security guards (loopback check, origin check, CSRF, auth token)
* Routing (GET → handler methods, POST → dispatch table)

This module is intentionally import-light so it can be used from test
suites without pulling in the full application stack.
"""

from __future__ import annotations

import hmac as _hmac
import json as _json
import logging
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast
from urllib.parse import parse_qs, unquote, urlparse

from spark.web.session_stream import serve_session_events
from spark.web.accounts import CSRF_HEADER
from spark.web.git_api import git_changes
from spark.web.device_admin import admin_write_paths, explicitly_denied_path
from spark.web.remote_api import (
    handle_pair_claim,
    handle_pair_code,
    handle_pair_devices,
    handle_pair_revoke,
    handle_remote_link,
    handle_remote_admin,
    handle_remote_status,
    handle_remote_stop,
    handle_push_status,
    handle_push_subscribe,
    handle_push_unsubscribe,
    handle_push_test,
    handle_remote_audit,
    handle_presence_heartbeat,
)

if TYPE_CHECKING:
    from spark.providers.routing import Budget, TaskType
from spark.web._handlers_goals import handle_goals_continue
from spark.web._handlers_hooks import handle_hooks, handle_hooks_get
from spark.web._handlers_audit import handle_audit_get
from spark.web._handlers_workbench import (
    handle_code_index_build,
    handle_code_index_get,
    handle_deliveries_get,
    handle_delivery_create,
    handle_delivery_export,
    handle_delivery_update,
    handle_inline_edit,
    handle_inline_edit_apply,
    handle_inline_edit_warmup,
    handle_workbench_get,
)
from spark.web._handlers import (
    _handle_queue,  # noqa: F401  (re-export for backward-compat)
    _handle_agents_md,
    _handle_approval,
    _handle_automations,
    _handle_automations_cron_check,
    _handle_cancel,
    _handle_chat,
    _handle_chat_stream,
    _handle_checkpoints_rollback,
    _handle_diagnostics,
    handle_debug,
    handle_debug_client_log,
    _handle_knowledge,
    _handle_memory,
    _handle_message_feedback,
    _handle_messages_delete,
    _handle_messages_truncate,
    _handle_demo_toggle,
    _handle_models_activate,
    _handle_models_delete,
    _handle_models_save,
    _handle_models_test,
    _handle_approval_profiles_activate,
    _handle_approval_profiles_delete,
    _handle_approval_profiles_save,
    _handle_permissions_rules,
    _handle_permissions_rules_delete,
    _handle_plugins,
    _handle_prompts,
    _handle_selfheal,
    _handle_skills,
    _handle_wiki,
    _handle_session_export,
    _handle_session_import,
    _handle_question_answer,
    _handle_session_lease,
    _handle_sessions_archive,
    _handle_sessions_approval,
    _handle_sessions_effort,
    _handle_sessions_pin,
    _handle_sessions_delete,
    _handle_sessions_fork,
    _handle_sessions_new,
    _handle_sessions_rename,
    _handle_sessions_switch,
    _handle_auto_select_models,
    _handle_discover_models,
    _handle_settings,
    _handle_shell,
    _handle_test,
    _history_messages,
)
from spark.web._httpbase import HandlerBase
from spark.web._handlers_auth import (
    auth_principal,
    handle_admin_users,
    handle_admin_users_action,
    handle_auth_change_password,
    handle_auth_login,
    handle_auth_logout,
    handle_auth_me,
)
from spark.web._routing import _route_state, resolve_workdir_image  # noqa: E402
from spark.web.browser_api import (  # noqa: E402
    handle_browser_action,
    handle_browser_close,
    handle_browser_navigate,
    handle_browser_shot,
    handle_browser_state,
    handle_browser_viewport,
)

logger = logging.getLogger(__name__)


def _secrets_compare(left: str, right: str) -> bool:
    return _hmac.compare_digest(left.encode("utf-8"), right.encode("utf-8"))

# ---------------------------------------------------------------------------
# 只读工具 API（文件查看 / 网页阅读）
# - 文件接口被严格限制在 state.workdir 之内（resolve + 前缀校验）
# - browse 复用 agent 的 web_fetch 通道（含 SSRF 防护），不做客户端渲染
# ---------------------------------------------------------------------------

_SKIP_DIRS = {".git", "__pycache__", "node_modules", ".venv", ".next", ".spark"}


_BUILTIN_SLASH_COMMANDS = (
    {
        "name": "compact",
        "description": "压缩当前上下文；可跟保留重点，如 /compact auth bug",
        "plugin": "",
    },
)


def _resolve_in_workdir(workdir: str, rel: str) -> Path | None:
    """Resolve *rel* (relative or absolute) inside *workdir*; None when escaping."""
    try:
        base = Path(workdir).resolve()
        target = (base / rel).resolve() if rel else base
        target.relative_to(base)
        return target
    except (ValueError, OSError):
        return None


WORKFLOW_RUNS_DIR = Path(".spark") / "workflow-runs"


def _workflow_state(workdir: str, name: str) -> dict[str, Any]:
    """Read a workflow run state JSON, restricted to .spark/workflow-runs."""
    base = (Path(workdir) / WORKFLOW_RUNS_DIR).resolve()
    safe = (name or "latest.json").strip()
    if "/" in safe or "\\" in safe or safe in {".", ".."} or not safe.endswith(".json"):
        return {"error": "invalid workflow state name"}
    target = (base / safe).resolve()
    try:
        target.relative_to(base)
    except ValueError:
        return {"error": "workflow state escapes runs dir"}
    if not target.is_file():
        return {"error": "not found"}
    try:
        raw = target.read_text(encoding="utf-8")
    except OSError as exc:
        return {"error": f"unreadable: {exc}"}
    if len(raw.encode("utf-8")) > 2_000_000:
        return {"error": "workflow state too large"}
    try:
        data = _json.loads(raw)
    except ValueError as exc:
        return {"error": f"invalid JSON: {exc}"}
    graph = data.get("graph") if isinstance(data, dict) else None
    if not isinstance(graph, dict):
        return {"error": "state has no graph"}
    return {
        "name": data.get("workflow") or safe,
        "statuses": data.get("statuses") or {},
        "graph": graph,
    }


def _fs_tree(workdir: str, rel: str) -> dict[str, Any]:
    base = _resolve_in_workdir(workdir, rel)
    if base is None:
        return {"error": "path outside workdir"}
    if not base.exists():
        return {"error": "not found"}
    if not base.is_dir():
        return {"error": "not a directory"}
    entries: list[dict[str, Any]] = []
    try:
        children = sorted(base.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
    except OSError:
        return {"error": "unreadable directory"}
    for p in children:
        if p.name in _SKIP_DIRS or p.name.startswith("."):
            continue
        if p.is_dir():
            entries.append({"name": p.name, "type": "dir"})
        else:
            try:
                size = p.stat().st_size
                mtime = int(p.stat().st_mtime)
            except OSError:
                size, mtime = 0, 0
            entries.append({"name": p.name, "type": "file", "size": size, "mtime": mtime})
        if len(entries) >= 500:
            break
    return {"path": str(base), "entries": entries}


_MAX_READ_CHARS = 100_000
_MAX_IMAGE_BYTES = 12 * 1024 * 1024
_IMAGE_MIME = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".bmp": "image/bmp",
    ".ico": "image/x-icon",
    ".avif": "image/avif",
}
_MAX_READ_BYTES = _MAX_READ_CHARS * 4


def _fs_read(
    workdir: str,
    rel: str,
    sandbox: Any = None,
    *,
    for_ui: bool = False,
    offset: int = 0,
    limit: int = _MAX_READ_CHARS,
) -> dict[str, Any]:
    """读取工作区文本文件的一段。

    大文件按字符分页返回（offset/limit），避免一次性把几十 MB 塞进前端；
    UTF-8 最坏 4 字节/字符，所以按 (offset+limit)*4 估字节窗口。
    """
    target = _resolve_in_workdir(workdir, rel)
    if target is None:
        return {"error": "path outside workdir"}
    if sandbox is not None and not sandbox.is_path_allowed(target, for_ui=for_ui):
        return {"error": "path protected by sandbox policy"}
    if not target.exists() or not target.is_file():
        return {"error": "not found"}
    offset = max(0, int(offset))
    limit = max(1, min(int(limit), _MAX_READ_CHARS))
    try:
        size = target.stat().st_size
        read_bytes = min(size, (offset + limit) * 4 + 64)
        with target.open("rb") as handle:
            raw = handle.read(read_bytes)
        head = raw[:8192] if offset == 0 else b""
        if b"\x00" in head:
            return {"name": target.name, "binary": True, "size": size}
    except OSError:
        return {"error": "unreadable file"}
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        if offset == 0 and size <= _MAX_READ_BYTES:
            return {"name": target.name, "binary": True, "size": size}
        text = raw.decode("utf-8", errors="ignore")
    chunk = text[offset : offset + limit]
    next_offset = offset + len(chunk)
    # 还有没读完：要么后面的字节没读，要么解出来的字符还没到末尾
    has_more = next_offset < len(text) or len(raw) < size
    return {
        "name": target.name,
        "path": str(target),
        "content": chunk,
        "size": size,
        "offset": offset,
        "next_offset": next_offset,
        "truncated": has_more,
        "has_more": has_more,
    }


def _browse(url: str) -> dict[str, Any]:
    from spark.tools.web import fetch_page

    try:
        return fetch_page(url, max_chars=12000)
    except Exception as exc:  # noqa: BLE001  (surface a friendly message)
        return {"url": url, "error": str(exc)}


def build_handler_class(html: str):
    """Build a BaseHTTPRequestHandler subclass bound to *html* content."""

    class Handler(HandlerBase):
        def setup(self) -> None:
            super().setup()
            self._extra_headers: dict[str, str] = {}

        def version_string(self) -> str:
            # Never advertise the interpreter version: it is free reconnaissance
            # for anyone who can reach a non-loopback bind.
            return "spark"

        def end_headers(self) -> None:
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
            # The UI is a local SPA: everything it needs is same-origin. Inline
            # styles are required by the diff/markdown renderers, so style-src
            # allows 'unsafe-inline' while script-src does not.
            self.send_header(
                "Content-Security-Policy",
                "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; "
                "object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
            )
            super().end_headers()

        def log_message(self, fmt: str, *args: object) -> None:
            import sys

            sys.stderr.write(f"{self.address_string()} - {fmt % args}\n")

        # ------------------------------------------------------------------
        # Security guards
        # ------------------------------------------------------------------
        def _is_loopback(self) -> bool:
            if self._is_relayed():
                return False
            if self._is_public_request():
                return False
            host = self.client_address[0] if self.client_address else ""
            return host in {"127.0.0.1", "::1", "localhost", "::ffff:127.0.0.1"}

        def _is_public_request(self) -> bool:
            """Requests arriving through the configured public origin are remote.

            A reverse proxy usually connects over loopback.  Without this check
            that proxy hop would inherit the local control role and turn the
            public URL into an unauthenticated admin surface.
            """
            state = _route_state(self)
            manager = getattr(state, "remote_access", None)
            return bool(manager is not None and manager.is_public_request(self))

        def _is_relayed(self) -> bool:
            """Mark requests forwarded by the outbound relay as remote.

            The relay agent connects to the loopback Web server, so source
            address alone would grant the local control role. The agent sets
            ``X-Spark-Relay: 1`` after stripping any client-supplied copy.
            """
            return (self.headers.get("X-Spark-Relay") or "").strip() == "1"

        def _server_is_loopback(self) -> bool:
            host = getattr(self.server, "server_address", ("",))[0]
            return host in {"127.0.0.1", "::1", "localhost"}

        def _service_port(self) -> int | None:
            port = getattr(self.server, "server_port", None)
            return port if isinstance(port, int) else None

        @staticmethod
        def _local_host(hostname: str) -> bool:
            return hostname.strip("[]").lower() in {"127.0.0.1", "::1", "localhost"}

        def _host_is_local(self) -> bool:
            host = (self.headers.get("Host") or "").strip()
            if not host:
                return True
            try:
                parsed = urlparse(f"http://{host}")
                hostname = parsed.hostname or ""
                port = parsed.port
            except ValueError:
                return False
            if parsed.username or parsed.password or parsed.path or parsed.params or parsed.query or parsed.fragment:
                return False
            state = _route_state(self)
            manager = getattr(state, "remote_access", None)
            if manager is not None and manager.is_public_host(hostname, port):
                return True
            if manager is not None and manager.is_lan_host(hostname, port):
                return True
            service_port = self._service_port()
            if service_port is None:
                return False
            if self._server_is_loopback() and not self._local_host(hostname):
                return False
            if not self._server_is_loopback() and not self._local_host(hostname):
                if not self.headers.get("X-Spark-Token"):
                    return False
            return port == service_port or (port is None and service_port in {80, 443})

        def _origin_allowed(self) -> bool:
            fetch_site = (self.headers.get("Sec-Fetch-Site") or "").strip().lower()
            if fetch_site == "cross-site":
                return False
            origin = (self.headers.get("Origin") or "").strip()
            if not origin:
                return True
            try:
                parsed = urlparse(origin)
                host = parsed.hostname or ""
                port = parsed.port
            except ValueError:
                return False
            service_port = self._service_port()
            if (
                service_port is None
                or parsed.username
                or parsed.password
                or parsed.path
                or parsed.params
                or parsed.query
                or parsed.fragment
            ):
                return False
            state = _route_state(self)
            manager = getattr(state, "remote_access", None)
            if manager is not None and manager.is_public_origin(
                parsed.scheme, host, port
            ):
                return True
            if manager is not None and manager.is_lan_origin(
                parsed.scheme, host, port
            ):
                return True
            if parsed.scheme != "http":
                return False
            if self._is_loopback():
                return self._local_host(host) and (
                    port == service_port or (port is None and service_port in {80, 443})
                )
            try:
                host_parsed = urlparse(f"http://{self.headers.get('Host', '')}")
                request_host = (host_parsed.hostname or "").lower()
                request_port = host_parsed.port or service_port
            except ValueError:
                return False
            return host.lower() == request_host and port == request_port

        def _auth_role(self) -> str | None:
            """Return the request role, preferring an account cookie when enabled.

            Legacy single-user mode keeps ``control``/``device``/``device_admin``.
            Accounts mode adds ``admin``/``member`` and treats loopback as the
            local break-glass administrator.
            """
            principal = auth_principal(self)
            if principal is not None:
                return str(principal.get("role") or "") or None
            public = self._is_public_request()
            if self._server_is_loopback() and not self._is_relayed() and not public:
                return "control"
            supplied = self.headers.get("X-Spark-Token") or ""
            state = _route_state(self)
            role = state.authorize_token(supplied) if supplied else None
            if role == "device":
                device = state.pairing.device_for_token(supplied)
                if device is not None and device.get("scope") == "device_admin":
                    role = "device_admin"
            if self._is_relayed() or public:
                # A relayed/public caller must use a paired-device token. The
                # break-glass control token is local-only even when a reverse
                # proxy reaches the Web server over loopback.
                return role if role in {"device", "device_admin"} else None
            return role

        def _device_may_write(self, path: str) -> bool:
            """Device tokens are for remote operation, not administrative control.

            A paired phone must start/stop turns, answer approvals, switch or
            rename sessions, inspect files/diffs and use the idle queue. It must
            not disable approval via settings, run a direct shell, install plugins,
            or mint/revoke pairing credentials.
            """
            return path in {
                "/api/chat",
                "/api/chat/stream",
                "/api/approval",
                "/api/question/answer",
                "/api/cancel",
                "/api/browser/navigate",
                "/api/browser/action",
                "/api/browser/viewport",
                "/api/browser/close",
                "/api/sessions/new",
                "/api/sessions/switch",
                "/api/sessions/rename",
                "/api/sessions/fork",
                "/api/sessions/archive",
                "/api/sessions/pin",
                "/api/sessions/effort",
                "/api/queue",
                "/api/deliveries",
                "/api/deliveries/update",
                "/api/inline_edit",
                "/api/inline_edit/apply",
                "/api/inline_edit/warmup",
                "/api/code_index",
                "/api/session/lease",
                "/api/push/subscribe",
                "/api/push/unsubscribe",
                "/api/presence/heartbeat",
                "/api/debug/client_log",
            }

        def _device_admin_may_write(self, path: str) -> bool:
            """device_admin may change non-shell settings and plugin toggles."""
            return self._device_may_write(path) or admin_write_paths(path)

        def _member_allowed_read(self, path: str) -> bool:
            if path in {"/api/auth/me", "/api/status", "/api/sessions", "/api/history"}:
                return True
            if path == "/api/sessions/search":
                return True
            if path.startswith("/api/sessions/"):
                parts = path[len("/api/sessions/") :].split("/")
                return len(parts) == 2 and parts[1] in {"pending", "events", "stream"}
            return False

        def _member_allowed_write(self, path: str) -> bool:
            return path in {
                "/api/auth/logout",
                "/api/auth/password",
                "/api/chat",
                "/api/chat/stream",
                "/api/cancel",
                "/api/approval",
                "/api/question/answer",
                "/api/sessions/new",
                "/api/sessions/switch",
                "/api/sessions/rename",
                "/api/sessions/archive",
                "/api/sessions/pin",
                "/api/sessions/fork",
                "/api/sessions/delete",
                "/api/messages/feedback",
            }

        def _guard(self, path: str) -> bool:
            if not self._host_is_local():
                self._json(403, {"error": "invalid host header"})
                return True
            if not self._origin_allowed():
                self._json(403, {"error": "cross-origin request rejected"})
                return True
            # Login and identity probing are intentionally reachable without a
            # session; every other API remains authenticated below.
            if path in {"/api/auth/login", "/api/auth/me"}:
                return False
            # Pairing claim is the one unauthenticated mutation: the short-lived
            # one-time code is the credential.  Host/origin checks still run.
            if path == "/api/pair/claim":
                return False
            role = self._auth_role()
            if role is None:
                self._json(
                    401,
                    {
                        "error": "unauthorized",
                        "hint": "remote access requires the X-Spark-Token header",
                    },
                )
                return True
            if role == "member":
                mutating = self.command not in {"GET", "HEAD", "OPTIONS"}
                allowed = (
                    self._member_allowed_write(path)
                    if mutating
                    else self._member_allowed_read(path)
                )
                if not allowed:
                    self._json(
                        403,
                        {
                            "error": "member accounts are chat-only",
                            "code": "member_scope_denied",
                        },
                    )
                    return True
            if role in {"device", "device_admin"}:
                if explicitly_denied_path(path):
                    self._json(
                        403,
                        {
                            "error": "this endpoint is not available to remote devices",
                            "code": "remote_path_denied",
                        },
                    )
                    return True
                mutating = self.command not in {"GET", "HEAD", "OPTIONS"}
                if role == "device_admin":
                    allowed = self._device_admin_may_write(path)
                    hint = (
                        "device_admin can change non-shell settings/plugins; "
                        "shell, PTY and remote-link endpoints stay local-only"
                    )
                else:
                    allowed = self._device_may_write(path)
                    hint = (
                        "use the local control token, or a 30-minute device_admin "
                        "scope from the remote panel"
                    )
                if mutating and not allowed:
                    self._json(
                        403,
                        {
                            "error": "device token cannot change this endpoint",
                            "hint": hint,
                        },
                    )
                    return True
                state = _route_state(self)
                token = self.headers.get("X-Spark-Token") or ""
                device = state.pairing.touch(
                    token,
                    path=path,
                    session_id=state.session_id,
                    user_agent=self.headers.get("User-Agent") or "",
                )
                if (
                    self.command not in {"GET", "HEAD", "OPTIONS"}
                    and device is not None
                    and path != "/api/presence/heartbeat"
                ):
                    audit = getattr(state, "audit", None)
                    if audit is not None:
                        audit.record(
                            str(device.get("id") or ""),
                            str(device.get("name") or "remote device"),
                            path.removeprefix("/api/").replace("/", "."),
                            detail=(
                                f"{self.command} {path} · session {state.session_id or '-'}"
                                f" · scope {role}"
                            ),
                            source="device",
                        )
            return False

        def _guard_mutation(self, path: str) -> bool:
            if self._guard(path):
                return True
            principal = auth_principal(self)
            if path != "/api/auth/login" and principal and principal.get("source") == "cookie":
                expected = str(principal.get("csrf") or "")
                supplied = str(self.headers.get(CSRF_HEADER) or "")
                if not expected or not supplied or not _secrets_compare(supplied, expected):
                    self._json(
                        403,
                        {"error": "CSRF token mismatch", "code": "csrf_mismatch"},
                    )
                    return True
            ctype = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if ctype and ctype != "application/json":
                self._json(
                    415,
                    {
                        "error": "unsupported content type",
                        "hint": "use application/json or the X-Spark-Token header",
                    },
                )
                return True
            return False

        # ------------------------------------------------------------------
        # Response helpers
        # ------------------------------------------------------------------
        def _json(self, code: int, body: dict | list) -> None:
            data = _json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            for key, value in getattr(self, "_extra_headers", {}).items():
                self.send_header(key, value)
            self._extra_headers = {}
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def _bytes(self, code: int, data: bytes, ctype: str, *, cache: str = "no-store") -> None:
            self.send_response(code)
            for key, value in getattr(self, "_extra_headers", {}).items():
                self.send_header(key, value)
            self._extra_headers = {}
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", cache)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def _html(self, request_path: str = "/") -> None:
            from spark.web.utils import _cache_control

            # Read index.html per request so a front-end publish takes effect
            # without restarting the process. Falls back to the startup snapshot
            # when the file is unreadable.
            ui_dir = getattr(self.server, "ui_dir", None)
            data = html.encode("utf-8")
            if ui_dir is not None:
                try:
                    data = (ui_dir / "index.html").read_bytes()
                except OSError:
                    pass
            self.send_response(200)
            for key, value in getattr(self, "_extra_headers", {}).items():
                self.send_header(key, value)
            self._extra_headers = {}
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            cc = _cache_control(request_path)
            if cc:
                self.send_header("Cache-Control", cc)
            self.end_headers()
            self.wfile.write(data)

        def _read_json(self) -> dict:
            from spark.web.utils import MAX_REQUEST_BYTES

            raw_length = (self.headers.get("Content-Length") or "0").strip()
            try:
                length = int(raw_length)
            except ValueError as exc:
                raise ValueError("invalid Content-Length") from exc
            if length < 0:
                raise ValueError("invalid Content-Length")
            if length > MAX_REQUEST_BYTES:
                raise ValueError("request body too large")
            raw = self.rfile.read(length) if length else b"{}"
            payload = _json.loads(raw.decode("utf-8") or "{}")
            if not isinstance(payload, dict):
                raise TypeError("request JSON must be an object")
            return payload

        # ------------------------------------------------------------------
        # Route dispatch — GET
        # ------------------------------------------------------------------
        def do_GET(self) -> None:
            path = urlparse(self.path).path
            if path.startswith("/api/") and self._guard(path):
                return
            self._handle_get(path)

        def _handle_get(self, path: str) -> None:
            from spark.web.utils import _CTYPES, _cache_control

            state = _route_state(self)
            if path == "/api/files":
                # 会话内图片：只允许读 <workdir>/.spark/images 下的图片文件。
                query = parse_qs(urlparse(self.path).query)
                target = resolve_workdir_image(
                    state.workdir, (query.get("path") or [""])[0]
                )
                if target is None:
                    self._json(404, {"error": "not found"})
                    return
                data = target.read_bytes()
                suffix = target.suffix.lower()
                ctype = "image/webp" if suffix == ".webp" else _CTYPES.get(suffix, "application/octet-stream")
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "private, no-store")
                self.end_headers()
                try:
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    pass
                return
            ui_dir = getattr(self.server, "ui_dir", None)
            if path in {"/", "/index.html"}:
                self._html(path)
                return
            if ui_dir is not None and not path.startswith("/api/"):
                rel = path.lstrip("/")
                if rel:
                    target = (ui_dir / rel).resolve()
                    try:
                        target.relative_to(ui_dir.resolve())
                    except ValueError:
                        self._json(404, {"error": "not found"})
                        return
                    if target.is_file():
                        data = target.read_bytes()
                        ctype = _CTYPES.get(target.suffix.lower(), "application/octet-stream")
                        self.send_response(200)
                        self.send_header("Content-Type", ctype)
                        self.send_header("Content-Length", str(len(data)))
                        cc = _cache_control(path)
                        if cc:
                            self.send_header("Cache-Control", cc)
                        self.end_headers()
                        self.wfile.write(data)
                        return
                    # 缺资源必须 404，绝不能回 index.html：旧版本页面/缓存里
                    # 引用的 assets/index-<旧哈希>.js 会被当作 HTML 以 200 返回，
                    # 浏览器按 JS 解析直接白屏，且 immutable 头会把错误结果钉在缓存里。
                    if rel.startswith("assets/") or Path(rel).suffix:
                        self._bytes(404, b'{"error": "not found"}', "application/json", cache="no-store")
                        return
                self._html(path)
                return
            if path == "/api/auth/me":
                handle_auth_me(self)
                return
            if path == "/api/admin/users":
                handle_admin_users(self)
                return
            if path == "/api/status":
                principal = auth_principal(self) or {}
                owner = str(principal.get("owner_id") or "admin")
                qs = parse_qs(urlparse(self.path).query)
                sid = (qs.get("session_id", [""])[0] or "").strip()
                if sid:
                    if not state.session_owned_by(sid, owner):
                        self._json(404, {"error": "unknown session"})
                        return
                else:
                    sid = state.owner_session_id(owner)
                payload = state.status(sid or None)
                role = str(principal.get("role") or "admin")
                payload["role"] = role
                payload["user"] = principal.get("user")
                if role == "member":
                    # A chat-only account must not learn the server path,
                    # provider endpoint, key state, MCP inventory or sandbox.
                    payload = {
                        key: payload.get(key)
                        for key in (
                            "session_id",
                            "role",
                            "user",
                            "model",
                            "display",
                            "context",
                            "session_tokens",
                        )
                    }
                self._json(200, payload)
                return
            if path == "/api/session/lease":
                _handle_session_lease(self, {})
                return
            if path == "/api/audit":
                handle_audit_get(self)
                return
            if path == "/api/diagnostics":
                _handle_diagnostics(self, {})
                return
            if path == "/api/debug":
                handle_debug(self, {})
                return
            if path == "/api/openapi.json":
                # P1：OpenAPI 合同层（前端 codegen 单一事实来源；见 web/api_spec.py）
                from spark.web.api_spec import OpenApiUnavailable, openapi_schema

                try:
                    schema = openapi_schema()
                except OpenApiUnavailable as exc:
                    self._json(503, {"error": str(exc), "hint": "pip install 'spark-agent[openapi]'"})
                    return
                self._json(200, schema)
                return
            if path == "/api/hooks":
                handle_hooks_get(self)
                return
            if path == "/api/config":
                state.ensure_default_profile()
                self._json(200, state.full_config())
                return
            if path == "/api/providers/presets":
                # 预设只在 CLI `spark providers` 里有，Web 设置页看不到，
                # 于是前端另抄了一份 provider 清单。这里把同一份 PRESETS
                # 暴露成只读接口，前端以它为准，避免第三份清单继续漂移。
                from spark.config import PROVIDER_NAMES as _PROVIDER_NAMES
                from spark.providers.presets import PRESETS as _PRESETS

                self._json(
                    200,
                    {
                        "providers": list(_PROVIDER_NAMES),
                        "presets": [p.as_dict() for p in _PRESETS],
                    },
                )
                return
            if path == "/api/routing/preview":
                from spark.providers.routing import describe_decision, route_for_cli

                qs = parse_qs(urlparse(self.path).query)
                decision = route_for_cli(
                    state.cfg,
                    tier_class=(qs.get("tier", ["auto"])[0] or "auto"),
                    task_type=cast("TaskType", qs.get("task", ["code"])[0] or "code"),
                    budget=cast("Budget", qs.get("budget", ["medium"])[0] or "medium"),
                )
                self._json(200, dict(describe_decision(decision)))
                return
            if path == "/api/workflow/state":
                qs = parse_qs(urlparse(self.path).query)
                name = (qs.get("name", ["latest.json"])[0] or "latest.json").strip()
                payload = _workflow_state(str(state.workdir), name)
                if "error" in payload:
                    self._json(404, payload)
                    return
                self._json(200, payload)
                return
            if path == "/api/cost":
                self._json(
                    200,
                    {
                        "session": state.store.session_token_usage(
                            state.session_id, model=state.cfg.provider.model
                        ),
                        "by_model": state.store.session_usage_by_model(state.session_id),
                        "by_profile": state.store.session_usage_by_profile(
                            state.session_id
                        ),
                        "budget_usd": float(
                            getattr(state.cfg.agent, "max_session_cost_usd", 0) or 0
                        )
                        or None,
                    },
                )
                return
            if path == "/api/models/scoreboard":
                # 只读本地调用记录；window 限制每模型样本数，避免全表聚合拖慢设置页。
                qs = parse_qs(urlparse(self.path).query)
                try:
                    window = max(10, min(1000, int(qs.get("window", ["200"])[0])))
                except ValueError:
                    window = 200
                from spark.providers.scoreboard import build_scoreboard

                rows = state.store.recent_model_calls(limit=window * 8)
                board = build_scoreboard(rows, window=window)
                self._json(200, board.to_dict())
                return
            if path == "/api/models":
                from spark.web._handlers_models import (
                    DEMO_PROFILE_ID,
                    _profile_api_key,
                    _profile_testable,
                )

                state.ensure_default_profile()
                profiles = [
                    {
                        "id": p.id,
                        "name": p.name,
                        "provider": p.provider,
                        "base_url": p.base_url,
                        "model": p.model,
                        "api_key_env": p.api_key_env,
                        "has_api_key": bool(_profile_api_key(p)),
                        "api_keys_count": len(p.api_keys),
                        "fallback_models": list(p.fallback_models),
                        "small_model": p.small_model,
                        "capabilities": p.capabilities.model_dump(),
                        "testable": _profile_testable(p),
                        "active": p.id == state.cfg.active_profile_id,
                    }
                    for p in state.cfg.model_profiles
                    if p.id != DEMO_PROFILE_ID
                ]
                self._json(200, {"profiles": profiles})
                return
            if path == "/api/agents_md":
                from spark.web.utils import MAX_AGENTS_MD_BYTES, _safe_agents_md_name

                safe_name = _safe_agents_md_name(state.cfg.context.agents_md)
                if safe_name is None:
                    self._json(400, {"error": "invalid agents_md filename"})
                    return
                path_md = _resolve_in_workdir(str(state.workdir), safe_name)
                if path_md is None:
                    self._json(400, {"error": "agents_md path escapes workdir"})
                    return
                content = ""
                exists = path_md.exists()
                if exists:
                    try:
                        with path_md.open("rb") as handle:
                            raw = handle.read(MAX_AGENTS_MD_BYTES + 1)
                    except OSError:
                        self._json(500, {"error": "unreadable agents_md file"})
                        return
                    if len(raw) > MAX_AGENTS_MD_BYTES:
                        self._json(
                            413,
                            {
                                "error": "agents_md file too large",
                                "max_bytes": MAX_AGENTS_MD_BYTES,
                            },
                        )
                        return
                    try:
                        content = raw.decode("utf-8")
                    except UnicodeDecodeError:
                        self._json(400, {"error": "agents_md file must be UTF-8"})
                        return
                self._json(
                    200,
                    {
                        "filename": state.cfg.context.agents_md,
                        "exists": exists,
                        "content": content,
                        "chars": len(content),
                        "max_fragment_chars": state.cfg.context.max_fragment_chars,
                    },
                )
                return
            if path == "/api/memory":
                query = parse_qs(urlparse(self.path).query)
                q = (query.get("q", [""])[0] or "").strip()
                from spark.memory.store import GLOBAL_SCOPE, workspace_scope

                current_scope = workspace_scope(state.workdir)
                requested = (query.get("scope", ["all"])[0] or "all").strip()
                if requested == "current":
                    scopes: tuple[str, ...] | None = (current_scope,)
                elif requested == "current+global":
                    scopes = (current_scope, GLOBAL_SCOPE)
                elif requested == "global":
                    scopes = (GLOBAL_SCOPE,)
                else:
                    scopes = None
                items = state.memory.list_memories(scopes=scopes)
                search_hits: list[dict] = []
                if q:
                    try:
                        search_scopes = (
                            (current_scope, GLOBAL_SCOPE)
                            if requested in {"current", "current+global"}
                            else scopes
                        )
                        for row, score in state.memory.search(
                            q, top_k=8, scopes=search_scopes
                        ):
                            entry = row.to_dict()
                            entry["score"] = score
                            search_hits.append(entry)
                    except Exception as exc:
                        search_hits = [{"error": str(exc)}]
                self._json(
                    200,
                    {
                        "items": items,
                        "search": search_hits,
                        "stats": state.memory.stats(scopes=scopes),
                        "scope": requested,
                        "current_scope": current_scope,
                        "global_scope": GLOBAL_SCOPE,
                    },
                )
                return
            if path == "/api/sessions":
                principal = auth_principal(self) or {}
                owner = str(principal.get("owner_id") or "admin")
                query = parse_qs(urlparse(self.path).query)
                include_archived = (query.get("include_archived", ["0"])[0] or "0") in {"1", "true", "yes"}
                rows = state.store.list_sessions(
                    include_archived=include_archived, owner_id=owner
                )
                sessions = [
                    {
                        **{
                            k: row.get(k)
                            for k in (
                                "id",
                                "title",
                                "keywords",
                                "workdir",
                                "model",
                                "created_at",
                                "updated_at",
                                "archived_at",
                                "pinned_at",
                            )
                        },
                        "busy": bool(
                            any(rt.busy for rt in [state.runtime_for(row["id"])] if rt is not None)
                            or (row["id"] == state.owner_session_id(owner) and state.busy)
                        ),
                    }
                    for row in rows
                    if row["workdir"] == str(state.workdir)
                ][:200]
                if str(principal.get("role") or "admin") == "member":
                    sessions = [{**row, "workdir": ""} for row in sessions]
                self._json(200, {"sessions": sessions, "current": state.owner_session_id(owner)})
                return
            # P1：按会话查询审批/提问挂起状态与可重放事件。放在 /api/sessions
            # 精确匹配之后，避免和 /api/sessions/search 抢路由。
            if path.startswith("/api/sessions/"):
                parts = path[len("/api/sessions/") :].split("/")
                if len(parts) == 2 and parts[1] in {"pending", "events", "stream"}:
                    session_id = unquote(parts[0])
                    principal = auth_principal(self) or {}
                    owner = str(principal.get("owner_id") or "admin")
                    if not state.session_owned_by(session_id, owner):
                        self._json(404, {"error": "unknown session"})
                        return
                    if parts[1] == "pending":
                        self._json(200, state.pending_for(session_id))
                        return
                    qs = parse_qs(urlparse(self.path).query)
                    try:
                        after_seq = int((qs.get("after_seq", ["0"])[0] or "0").strip())
                    except ValueError:
                        after_seq = 0
                    after_seq = max(0, after_seq)
                    if parts[1] == "stream":
                        serve_session_events(self, state, session_id, after_seq)
                        return
                    self._json(200, state.events_for(session_id, after_seq))
                    return
            if path == "/api/sessions/search":
                # 全文检索（FTS5 trigram，中文子串友好）。侧栏此前只在已加载的
                # 会话标题/keywords/model 里过滤，搜不到消息正文；store 里早就有
                # 这套检索能力，只是没接线。
                qs = parse_qs(urlparse(self.path).query)
                q = (qs.get("q", [""])[0] or "").strip()
                try:
                    limit = int((qs.get("limit", ["20"])[0] or "20").strip())
                except ValueError:
                    limit = 20
                limit = max(1, min(limit, 100))
                if not q:
                    self._json(200, {"hits": []})
                    return
                try:
                    hits = state.store.search(q, limit=limit)
                except Exception as exc:  # noqa: BLE001 — 检索失败给空结果而非 500
                    logger.debug("session search failed: %s", exc)
                    hits = []
                principal = auth_principal(self) or {}
                owner = str(principal.get("owner_id") or "admin")
                # 侧栏默认展示「已归档」会话（带标签、可恢复），检索范围与之一致，
                # 否则会出现"列表里看得见、搜却搜不到"的怪现象。
                owned_ids = {
                    row["id"]
                    for row in state.store.list_sessions(owner_id=owner, include_archived=True)
                }
                self._json(
                    200,
                    {
                        "hits": [
                            ({**h, "workdir": ""} if str(principal.get("role") or "admin") == "member" else h)
                            for h in hits
                            if h.get("workdir") == str(state.workdir)
                            and h.get("id") in owned_ids
                        ]
                    },
                )
                return
            if path == "/api/checkpoints":
                cps = state.store.list_checkpoints(state.session_id)
                self._json(200, {"checkpoints": cps})
                return
            # P2 上下文合同：turn 级重放记录（当前会话）
            if path == "/api/replays":
                from spark.core.replay import load_replays

                records = load_replays(state.session_id)
                turns = []
                for i, record in enumerate(records):
                    t = record.get("turn") or {}
                    turns.append(
                        {
                            "index": i,
                            "prompt": (t.get("prompt") or "")[:120],
                            "status": t.get("status"),
                            "duration_ms": t.get("duration_ms"),
                            "tools": len(t.get("tool_calls") or []),
                            "resumed": t.get("resumed", False),
                            "text_preview": (t.get("text") or "")[:160],
                            "usage": t.get("usage"),
                            "model": record.get("model"),
                            "recorded_at": record.get("recorded_at"),
                        }
                    )
                self._json(200, {"session_id": state.session_id, "turns": turns})
                return
            if path == "/api/replays/turn":
                from spark.core.replay import load_replays

                query = parse_qs(urlparse(self.path).query)
                try:
                    index = int((query.get("index", ["0"])[0] or "0").strip())
                except ValueError:
                    index = -1
                records = load_replays(state.session_id)
                if index < 0 or index >= len(records):
                    self._json(404, {"error": f"turn index out of range (0..{len(records) - 1})"})
                    return
                self._json(200, records[index])
                return
            # P2 双粒度时间机器：检查点 + 消息级 undo 统一时间轴
            if path == "/api/timeline":
                checkpoints = state.store.list_checkpoints(state.session_id)
                messages = state.store.list_message_briefs(state.session_id, limit=200)
                self._json(
                    200,
                    {
                        "session_id": state.session_id,
                        "checkpoints": checkpoints,
                        "messages": messages,
                    },
                )
                return
            # 只读能力注册表：工具/技能/MCP 的统一索引，不新建执行层。
            if path == "/api/capabilities":
                from spark.web._handlers_capabilities import handle_capabilities

                handle_capabilities(self)
                return
            # H5：自定义命令目录（供命令面板补全）
            if path == "/api/commands":
                from spark.slash import discover_commands

                items = [
                    *_BUILTIN_SLASH_COMMANDS,
                    *(
                        {"name": c.name, "description": c.description, "plugin": c.plugin}
                        for c in discover_commands(state.workdir)
                    ),
                ]
                self._json(200, {"commands": items})
                return
            if path == "/api/history":
                principal = auth_principal(self) or {}
                owner = str(principal.get("owner_id") or "admin")
                sid = state.owner_session_id(owner)
                self._json(
                    200,
                    {
                        "session_id": sid,
                        "messages": _history_messages(state, sid),
                        "goal": state.store.get_active_goal(sid),
                        "role": str(principal.get("role") or "admin"),
                    },
                )
                return
            if path == "/api/git/changes":
                self._json(200, git_changes(str(state.workdir)))
                return
            if path == "/api/pair/devices":
                handle_pair_devices(self, {})
                return
            if path == "/api/remote/status":
                handle_remote_status(self, {})
                return
            if path == "/api/push/status":
                handle_push_status(self, {})
                return
            if path == "/api/remote/audit":
                handle_remote_audit(self, {})
                return
            if path == "/api/workbench":
                handle_workbench_get(self)
                return
            if path == "/api/deliveries":
                handle_deliveries_get(self)
                return
            if path == "/api/deliveries/export":
                handle_delivery_export(self)
                return
            if path == "/api/code_index":
                handle_code_index_get(self)
                return
            if path == "/api/metrics":
                qs = parse_qs(urlparse(self.path).query)
                sid = (qs.get("session_id", [""])[0] or state.session_id or "").strip()
                if sid and state.runtime_for(sid) is None and sid != state.session_id:
                    self._json(404, {"error": "unknown session"})
                    return
                self._json(200, {"session_id": sid, "metrics": state.store.list_turn_metrics(sid, limit=50)})
                return
            if path == "/api/goals":
                from spark.web._handlers_goals import handle_goals_get

                handle_goals_get(self)
                return
            if path == "/api/queue":
                state = _route_state(self)
                queue = getattr(state, "queue", None)
                if queue is None:
                    self._json(503, {"error": "task queue unavailable"})
                else:
                    self._json(200, queue.status())
                return
            if path == "/api/autopilot":
                from spark.web._handlers_queue import handle_autopilot_runs

                handle_autopilot_runs(self)
                return
            if path == "/api/teams":
                from spark.web._handlers_teams import handle_teams

                handle_teams(self)
                return
            if path == "/api/evals":
                from spark.web._handlers_evals import handle_evals

                handle_evals(self)
                return
            if path == "/api/fs/tree":
                query = parse_qs(urlparse(self.path).query)
                rel = (query.get("path", [""])[0] or "").strip()
                self._json(200, _fs_tree(str(state.workdir), rel))
                return
            if path == "/api/fs/raw":
                # 工作区图片预览：只回栅格图，避免把任意二进制当资源对外发。
                query = parse_qs(urlparse(self.path).query)
                rel = (query.get("path", [""])[0] or "").strip()
                target = _resolve_in_workdir(str(state.workdir), rel)
                if target is None:
                    self._json(404, {"error": "path outside workdir"})
                    return
                if state.sandbox is not None and not state.sandbox.is_path_allowed(target, for_ui=True):
                    self._json(403, {"error": "path protected by sandbox policy"})
                    return
                if not target.exists() or not target.is_file():
                    self._json(404, {"error": "not found"})
                    return
                mime = _IMAGE_MIME.get(target.suffix.lower())
                if mime is None:
                    self._json(415, {"error": "unsupported preview type"})
                    return
                try:
                    if target.stat().st_size > _MAX_IMAGE_BYTES:
                        self._json(413, {"error": "image too large"})
                        return
                    data = target.read_bytes()
                except OSError:
                    self._json(500, {"error": "unreadable file"})
                    return
                self._bytes(200, data, mime, cache="private, max-age=30")
                return
            if path == "/api/fs/read":
                query = parse_qs(urlparse(self.path).query)
                rel = (query.get("path", [""])[0] or "").strip()
                try:
                    offset = int(query.get("offset", ["0"])[0] or 0)
                except ValueError:
                    offset = 0
                self._json(
                    200,
                    _fs_read(str(state.workdir), rel, state.sandbox, for_ui=True, offset=offset),
                )
                return
            if path == "/api/browser/state":
                handle_browser_state(self)
                return
            if path == "/api/browser/shot":
                handle_browser_shot(self)
                return
            if path == "/api/browse":
                query = parse_qs(urlparse(self.path).query)
                url = (query.get("url", [""])[0] or "").strip()
                if not url:
                    self._json(400, {"error": "url required"})
                    return
                self._json(200, _browse(url))
                return
            # P1-5：内置终端（PTY）——SSE 读流（写/开/关走 POST）
            if path == "/api/pty/stream":
                from spark.web.pty_api import handle_pty_stream

                handle_pty_stream(self)
                return
            # P1-7：MCP registry 聚合代理——搜索 + 国内可用性过滤
            if path == "/api/mcp/registry/search":
                query = parse_qs(urlparse(self.path).query)
                q = (query.get("q", [""])[0] or "").strip()
                limit_s = (query.get("limit", ["20"])[0] or "20").strip()
                include_unavailable = (
                    query.get("include_unavailable", ["0"])[0] or "0"
                ).strip() == "1"
                from spark.mcp_registry import search_servers

                try:
                    limit = int(limit_s)
                except ValueError:
                    limit = 20
                try:
                    result = search_servers(q, limit=limit, include_unavailable=include_unavailable)
                except Exception as exc:  # noqa: BLE001 — 代理层兜底，UI 给错误态
                    self._json(
                        200,
                        {"items": [], "source": "offline", "error": str(exc), "filtered_out": 0},
                    )
                    return
                self._json(200, result)
                return
            self._json(404, {"error": "not found"})

        # ------------------------------------------------------------------
        # Route dispatch — POST
        # ------------------------------------------------------------------
        def do_POST(self) -> None:
            path = urlparse(self.path).path
            if self._guard_mutation(path):
                return
            try:
                body = self._read_json()
            except (_json.JSONDecodeError, UnicodeDecodeError, TypeError) as exc:
                self._json(400, {"error": str(exc) or "invalid json"})
                return
            except ValueError as exc:
                self._json(413, {"error": str(exc)})
                return

            handler_fn = _POST_HANDLERS.get(path)
            if handler_fn is not None:
                handler_fn(self, body)
                return
            self._json(404, {"error": "not found"})

    return Handler


# ======================================================================
# POST dispatch table — wired from spark.web._handlers
# ======================================================================
_POST_HANDLERS: dict[str, Any] = {
    "/api/auth/login": handle_auth_login,
    "/api/auth/logout": handle_auth_logout,
    "/api/auth/password": handle_auth_change_password,
    "/api/admin/users": handle_admin_users_action,
    "/api/models/save": _handle_models_save,
    "/api/models/delete": _handle_models_delete,
    "/api/models/activate": _handle_models_activate,
    "/api/models/test": _handle_models_test,
    "/api/demo": _handle_demo_toggle,
    "/api/debug/client_log": handle_debug_client_log,
    "/api/automations": _handle_automations,
    "/api/queue": _handle_queue,
    "/api/goals/continue": handle_goals_continue,
    "/api/deliveries": handle_delivery_create,
    "/api/deliveries/update": handle_delivery_update,
    "/api/inline_edit": handle_inline_edit,
    "/api/inline_edit/apply": handle_inline_edit_apply,
    "/api/inline_edit/warmup": handle_inline_edit_warmup,
    "/api/code_index": handle_code_index_build,
    "/api/automations/cron_check": _handle_automations_cron_check,
    "/api/permissions/rules": _handle_permissions_rules,
    "/api/permissions/rules/delete": _handle_permissions_rules_delete,
    "/api/approval_profiles/save": _handle_approval_profiles_save,
    "/api/approval_profiles/delete": _handle_approval_profiles_delete,
    "/api/approval_profiles/activate": _handle_approval_profiles_activate,
    "/api/agents_md": _handle_agents_md,
    "/api/memory": _handle_memory,
    "/api/cancel": _handle_cancel,
    "/api/session/lease": _handle_session_lease,
    "/api/checkpoints/rollback": _handle_checkpoints_rollback,
    "/api/messages/truncate": _handle_messages_truncate,
    "/api/messages/delete": _handle_messages_delete,
    "/api/messages/feedback": _handle_message_feedback,
    "/api/approval": _handle_approval,
    "/api/question/answer": _handle_question_answer,
    "/api/sessions/new": _handle_sessions_new,
    "/api/sessions/delete": _handle_sessions_delete,
    "/api/sessions/switch": _handle_sessions_switch,
    "/api/sessions/rename": _handle_sessions_rename,
    "/api/sessions/fork": _handle_sessions_fork,
    "/api/sessions/archive": _handle_sessions_archive,
    "/api/sessions/approval": _handle_sessions_approval,
    "/api/sessions/effort": _handle_sessions_effort,
    "/api/sessions/pin": _handle_sessions_pin,
    "/api/selfheal": _handle_selfheal,
    "/api/sessions/export": _handle_session_export,
    "/api/sessions/import": _handle_session_import,
    "/api/chat/stream": _handle_chat_stream,
    "/api/chat": _handle_chat,
    "/api/skills": _handle_skills,
    "/api/prompts": _handle_prompts,
    "/api/plugins": _handle_plugins,
    "/api/knowledge": _handle_knowledge,
    "/api/hooks": handle_hooks,
    "/api/wiki": _handle_wiki,
    "/api/settings": _handle_settings,
    "/api/models/discover": _handle_discover_models,
    "/api/models/auto-select": _handle_auto_select_models,
    "/api/test": _handle_test,
    "/api/shell": _handle_shell,
    "/api/browser/navigate": handle_browser_navigate,
    "/api/browser/action": handle_browser_action,
    "/api/browser/viewport": handle_browser_viewport,
    "/api/browser/close": handle_browser_close,
    "/api/pair/code": handle_pair_code,
    "/api/pair/claim": handle_pair_claim,
    "/api/pair/revoke": handle_pair_revoke,
    "/api/remote/link": handle_remote_link,
    "/api/remote/admin": handle_remote_admin,
    "/api/remote/stop": handle_remote_stop,
    "/api/push/subscribe": handle_push_subscribe,
    "/api/push/unsubscribe": handle_push_unsubscribe,
    "/api/push/test": handle_push_test,
    "/api/presence/heartbeat": handle_presence_heartbeat,
}

# P1-5：内置终端（PTY）写路径（读流是 GET /api/pty/stream，见 _handle_get）
from spark.web.pty_api import (
    handle_pty_close as _pty_close,
    handle_pty_open as _pty_open,
    handle_pty_resize as _pty_resize,
    handle_pty_write as _pty_write,
)

_POST_HANDLERS.update(
    {
        "/api/pty/open": _pty_open,
        "/api/pty/write": _pty_write,
        "/api/pty/resize": _pty_resize,
        "/api/pty/close": _pty_close,
    }
)
