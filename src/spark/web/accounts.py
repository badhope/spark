"""Account authentication for the self-hosted Spark Web UI.

This is deliberately small and dependency-free: SQLite, ``scrypt`` password
hashes, and opaque server-side session tokens. No JWT is used because we need
immediate revocation and a cookie that JavaScript cannot read.

Threat model notes:
* Passwords are never stored or logged in plaintext.
* Session tokens are stored as SHA-256 digests; a database leak does not hand
  out usable cookies.
* Login is rate-limited per username + client address.
* CSRF is enforced by the HTTP layer with a synchronizer token returned by
  ``/api/auth/me``; the cookie itself is HttpOnly and SameSite=Lax.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

COOKIE_NAME = "spark_auth"
CSRF_HEADER = "X-Spark-CSRF"
ADMIN_SESSION_TTL = 12 * 60 * 60
MEMBER_SESSION_TTL = 7 * 24 * 60 * 60
MAX_FAILURES = 5
FAILURE_WINDOW = 15 * 60
LOCK_SECONDS = 5 * 60
USERNAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{2,31}$")
MIN_PASSWORD = 10
MAX_PASSWORD = 256

# A fixed valid hash used when the username does not exist, so a missing user
# costs the same scrypt work as a wrong password (timing oracle resistance).
_DUMMY_HASH = (
    "scrypt$16384$8$1$MDAwMDAwMDAwMDAwMDAwMA=="
    "$K4Xc9j5Jf3y0eQ6zW8l1n7v2mB5cD9sA0pR4tU6hV8xY="
)


class AccountError(Exception):
    """A safe, user-facing account error."""

    def __init__(self, message: str, code: str = "account_error", status: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.status = status


@dataclass(frozen=True)
class AuthUser:
    id: int
    username: str
    role: str
    disabled: bool

    @property
    def is_admin(self) -> bool:
        return self.role == "admin" and not self.disabled

    @property
    def owner_id(self) -> str:
        return "admin" if self.role == "admin" else f"user:{self.id}"

    def public(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "username": self.username,
            "role": self.role,
            "disabled": self.disabled,
        }


@dataclass(frozen=True)
class AuthSession:
    user: AuthUser
    csrf: str
    expires_at: int


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _unb64(text: str) -> bytes:
    return base64.b64decode(text.encode("ascii"))


def hash_password(password: str, *, n: int = 2**14, r: int = 8, p: int = 1) -> str:
    """Hash a password with scrypt (OWASP-recommended memory-hard KDF)."""
    if not isinstance(password, str) or not password:
        raise AccountError("password is required", "password_required")
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=64
    )
    return f"scrypt${n}${r}${p}${_b64(salt)}${_b64(digest)}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n_s, r_s, p_s, salt_s, digest_s = stored.split("$", 5)
        if scheme != "scrypt":
            return False
        n, r, p = int(n_s), int(r_s), int(p_s)
        if n < 2**12 or n > 2**20 or r < 1 or r > 32 or p < 1 or p > 8:
            return False
        salt = _unb64(salt_s)
        expected = _unb64(digest_s)
        actual = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=len(expected)
        )
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def validate_username(username: str) -> str:
    value = (username or "").strip()
    if not USERNAME_RE.fullmatch(value):
        raise AccountError(
            "用户名需为 3-32 位字母、数字、点、下划线或连字符",
            "invalid_username",
        )
    return value


def validate_password(password: str) -> str:
    if not isinstance(password, str) or len(password) < MIN_PASSWORD:
        raise AccountError(
            f"密码至少 {MIN_PASSWORD} 位",
            "weak_password",
        )
    if len(password) > MAX_PASSWORD:
        raise AccountError("密码过长", "password_too_long")
    return password


def _token_digest(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class AccountStore:
    """SQLite-backed users and opaque login sessions."""

    def __init__(self, path: Path | str) -> None:
        self.path = Path(path) if isinstance(path, str) else path
        if isinstance(self.path, Path):
            self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(
            str(self.path) if not isinstance(self.path, Path) else str(self.path),
            check_same_thread=False,
        )
        self._conn.row_factory = sqlite3.Row
        self._init()

    def _init(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS users (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
                    password_hash TEXT NOT NULL,
                    role TEXT NOT NULL DEFAULT 'member'
                        CHECK (role IN ('admin', 'member')),
                    disabled INTEGER NOT NULL DEFAULT 0,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    last_login_at INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS auth_sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id INTEGER NOT NULL,
                    csrf TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    expires_at INTEGER NOT NULL,
                    last_seen_at INTEGER NOT NULL,
                    ip TEXT NOT NULL DEFAULT '',
                    user_agent TEXT NOT NULL DEFAULT '',
                    FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_auth_sessions_user
                    ON auth_sessions(user_id);
                CREATE INDEX IF NOT EXISTS idx_auth_sessions_expiry
                    ON auth_sessions(expires_at);
                CREATE TABLE IF NOT EXISTS login_attempts (
                    key TEXT PRIMARY KEY,
                    failures INTEGER NOT NULL DEFAULT 0,
                    last_at INTEGER NOT NULL,
                    locked_until INTEGER NOT NULL DEFAULT 0
                );
                """
            )
            self._conn.commit()
            self._purge_locked()

    def _purge_locked(self) -> None:
        now = int(time.time())
        self._conn.execute("DELETE FROM auth_sessions WHERE expires_at <= ?", (now,))
        self._conn.execute(
            "DELETE FROM login_attempts WHERE last_at < ? AND locked_until <= ?",
            (now - FAILURE_WINDOW, now),
        )
        self._conn.commit()

    # -- users ------------------------------------------------------------
    def count_users(self) -> int:
        with self._lock:
            row = self._conn.execute("SELECT COUNT(*) AS n FROM users").fetchone()
            return int(row["n"] if row else 0)

    def count_admins(self) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT COUNT(*) AS n FROM users WHERE role='admin' AND disabled=0"
            ).fetchone()
            return int(row["n"] if row else 0)

    def create_user(
        self, username: str, password: str, *, role: str = "member"
    ) -> AuthUser:
        username = validate_username(username)
        validate_password(password)
        if role not in {"admin", "member"}:
            raise AccountError("invalid role", "invalid_role")
        now = int(time.time())
        with self._lock:
            try:
                cur = self._conn.execute(
                    "INSERT INTO users(username,password_hash,role,created_at,updated_at) "
                    "VALUES (?,?,?,?,?)",
                    (username, hash_password(password), role, now, now),
                )
                self._conn.commit()
            except sqlite3.IntegrityError as exc:
                raise AccountError("用户名已存在", "username_exists", 409) from exc
            row = self._conn.execute(
                "SELECT * FROM users WHERE id=?", (cur.lastrowid,)
            ).fetchone()
        return self._user(row)

    def ensure_admin(self, username: str, password: str) -> AuthUser | None:
        """Create the first admin once. Never silently resets an existing admin."""
        if self.count_users() > 0:
            return None
        return self.create_user(username, password, role="admin")

    def list_users(self) -> list[AuthUser]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM users ORDER BY role='admin' DESC, id ASC"
            ).fetchall()
        return [self._user(r) for r in rows]

    def get_user(self, user_id: int) -> AuthUser | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM users WHERE id=?", (int(user_id),)
            ).fetchone()
        return self._user(row) if row else None

    def set_disabled(self, user_id: int, disabled: bool) -> AuthUser:
        with self._lock:
            user = self.get_user(user_id)
            if user is None:
                raise AccountError("用户不存在", "user_not_found", 404)
            if user.role == "admin" and disabled and self.count_admins() <= 1:
                raise AccountError("不能停用最后一个管理员", "last_admin", 409)
            self._conn.execute(
                "UPDATE users SET disabled=?, updated_at=? WHERE id=?",
                (1 if disabled else 0, int(time.time()), user_id),
            )
            self._conn.commit()
            if disabled:
                self._conn.execute("DELETE FROM auth_sessions WHERE user_id=?", (user_id,))
                self._conn.commit()
        return self.get_user(user_id)  # type: ignore[return-value]

    def reset_password(self, user_id: int, password: str) -> None:
        validate_password(password)
        with self._lock:
            user = self.get_user(user_id)
            if user is None:
                raise AccountError("用户不存在", "user_not_found", 404)
            self._conn.execute(
                "UPDATE users SET password_hash=?, updated_at=? WHERE id=?",
                (hash_password(password), int(time.time()), user_id),
            )
            self._conn.execute("DELETE FROM auth_sessions WHERE user_id=?", (user_id,))
            self._conn.commit()

    def change_password(self, user_id: int, old_password: str, new_password: str) -> None:
        validate_password(new_password)
        with self._lock:
            user = self.get_user(user_id)
            if user is None or not self._user_password_matches(user_id, old_password):
                raise AccountError("原密码不正确", "bad_old_password", 403)
            self._conn.execute(
                "UPDATE users SET password_hash=?, updated_at=? WHERE id=?",
                (hash_password(new_password), int(time.time()), user_id),
            )
            self._conn.commit()

    def _user_password_matches(self, user_id: int, password: str) -> bool:
        row = self._conn.execute(
            "SELECT password_hash FROM users WHERE id=?", (int(user_id),)
        ).fetchone()
        return bool(row and verify_password(password, str(row["password_hash"])))

    # -- login -------------------------------------------------------------
    def authenticate(
        self,
        username: str,
        password: str,
        *,
        client_key: str = "",
    ) -> AuthUser:
        username = (username or "").strip()
        key = f"{username.lower()}|{client_key}"
        now = int(time.time())
        with self._lock:
            attempt = self._conn.execute(
                "SELECT * FROM login_attempts WHERE key=?", (key,)
            ).fetchone()
            if attempt and now - int(attempt["last_at"]) > FAILURE_WINDOW:
                attempt = None
            if attempt and int(attempt["locked_until"]) > now:
                raise AccountError(
                    "登录尝试过多，请稍后再试",
                    "login_locked",
                    429,
                )
            row = self._conn.execute(
                "SELECT * FROM users WHERE username=? COLLATE NOCASE", (username,)
            ).fetchone()
            stored = str(row["password_hash"]) if row else _DUMMY_HASH
            ok = verify_password(password, stored)
            if not row or not ok or bool(row["disabled"]):
                failures = 1 if not attempt else int(attempt["failures"]) + 1
                locked_until = now + LOCK_SECONDS if failures >= MAX_FAILURES else 0
                self._conn.execute(
                    "INSERT INTO login_attempts(key,failures,last_at,locked_until) "
                    "VALUES (?,?,?,?) ON CONFLICT(key) DO UPDATE SET "
                    "failures=excluded.failures,last_at=excluded.last_at,"
                    "locked_until=excluded.locked_until",
                    (key, failures, now, locked_until),
                )
                self._conn.commit()
                raise AccountError("用户名或密码错误", "bad_credentials", 401)
            self._conn.execute("DELETE FROM login_attempts WHERE key=?", (key,))
            self._conn.execute(
                "UPDATE users SET last_login_at=? WHERE id=?",
                (now, int(row["id"])),
            )
            self._conn.commit()
            return self._user(row)

    # -- sessions ----------------------------------------------------------
    def create_session(
        self,
        user: AuthUser,
        *,
        ip: str = "",
        user_agent: str = "",
    ) -> tuple[str, AuthSession]:
        if user.disabled:
            raise AccountError("账号已停用", "account_disabled", 403)
        now = int(time.time())
        ttl = ADMIN_SESSION_TTL if user.role == "admin" else MEMBER_SESSION_TTL
        token = secrets.token_urlsafe(32)
        csrf = secrets.token_urlsafe(24)
        with self._lock:
            self._conn.execute(
                "INSERT INTO auth_sessions(token_hash,user_id,csrf,created_at,"
                "expires_at,last_seen_at,ip,user_agent) VALUES (?,?,?,?,?,?,?,?)",
                (
                    _token_digest(token),
                    user.id,
                    csrf,
                    now,
                    now + ttl,
                    now,
                    ip[:128],
                    user_agent[:256],
                ),
            )
            self._conn.commit()
        return token, AuthSession(user=user, csrf=csrf, expires_at=now + ttl)

    def resolve_session(self, token: str) -> AuthSession | None:
        if not token:
            return None
        now = int(time.time())
        digest = _token_digest(token)
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM auth_sessions WHERE token_hash=?", (digest,)
            ).fetchone()
            if not row:
                return None
            if int(row["expires_at"]) <= now:
                self._conn.execute(
                    "DELETE FROM auth_sessions WHERE token_hash=?", (digest,)
                )
                self._conn.commit()
                return None
            user = self.get_user(int(row["user_id"]))
            if user is None or user.disabled:
                self._conn.execute(
                    "DELETE FROM auth_sessions WHERE token_hash=?", (digest,)
                )
                self._conn.commit()
                return None
            if now - int(row["last_seen_at"]) > 60:
                self._conn.execute(
                    "UPDATE auth_sessions SET last_seen_at=? WHERE token_hash=?",
                    (now, digest),
                )
                self._conn.commit()
            return AuthSession(user=user, csrf=str(row["csrf"]), expires_at=int(row["expires_at"]))

    def revoke_session(self, token: str) -> None:
        if not token:
            return
        with self._lock:
            self._conn.execute(
                "DELETE FROM auth_sessions WHERE token_hash=?", (_token_digest(token),)
            )
            self._conn.commit()

    def revoke_user_sessions(self, user_id: int) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM auth_sessions WHERE user_id=?", (int(user_id),))
            self._conn.commit()

    def _user(self, row: sqlite3.Row) -> AuthUser:
        return AuthUser(
            id=int(row["id"]),
            username=str(row["username"]),
            role=str(row["role"]),
            disabled=bool(row["disabled"]),
        )


def parse_cookie(header: str, name: str = COOKIE_NAME) -> str:
    """Parse a Cookie header without assuming a third-party library."""
    for part in (header or "").split(";"):
        key, sep, value = part.strip().partition("=")
        if sep and key == name:
            return value.strip()
    return ""
