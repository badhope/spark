"""sessions mixin for SessionStore (behaviour unchanged)."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path

from spark.adapters.storage.sqlite._surface import StoreMixinSurface


class SessionsMixin(StoreMixinSurface):
    """Methods extracted from SessionStore; relies on the store connection/lock."""

    def create_session(
        self,
        workdir: Path,
        model: str,
        title: str = "untitled",
        *,
        owner_id: str = "admin",
        model_profile_id: str = "",
    ) -> str:
        """Create a new session row and return its id."""
        sid = uuid.uuid4().hex[:12]
        now = int(time.time())
        with self._lock:
            self._conn.execute(
                "INSERT INTO sessions "
                "(id, workdir, model, created_at, updated_at, title, owner_id, model_profile_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    sid,
                    str(workdir.resolve()),
                    model,
                    now,
                    now,
                    title,
                    str(owner_id or "admin"),
                    str(model_profile_id or ""),
                ),
            )
            # 新会话必须立刻进标题索引：此前只靠启动时的 backfill 兜底，
            # 本次进程内新建的会话标题在重启前一直搜不到。
            self._fts_sync_title(sid, title)
            self._conn.commit()
        return sid


    def list_sessions(
        self, *, include_archived: bool = False, owner_id: str | None = None
    ) -> list[dict]:
        """Return active sessions (or all) ordered by most-recently-updated first.

        ``owner_id=None`` keeps the legacy admin/all behavior; account-scoped
        callers must pass their owner id so a member never sees another user's
        history.
        """
        sql = (
            "SELECT id, workdir, model, created_at, updated_at, title, keywords, "
            "archived_at, pinned_at, owner_id, model_profile_id FROM sessions"
        )
        clauses: list[str] = []
        params: list[object] = []
        if not include_archived:
            clauses.append("archived_at = 0")
        if owner_id is not None:
            clauses.append("owner_id = ?")
            params.append(str(owner_id))
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY pinned_at DESC, updated_at DESC"
        with self._lock:
            rows = self._conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]


    def archive_session(self, session_id: str, archived: bool = True) -> dict | None:
        """Archive/restore a session while keeping every message and checkpoint."""
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET archived_at = ?, updated_at = ? WHERE id = ?",
                (int(time.time()) if archived else 0, int(time.time()), session_id),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            return dict(row) if row else None


    def set_session_model_profile(
        self, session_id: str, profile_id: str, model: str | None = None
    ) -> dict | None:
        """Bind one session to a model profile without changing its activity time.

        ``model`` keeps the sidebar row's display model in sync with the
        profile selected for this session; activation otherwise leaves a stale
        ``小学生公益自研-V2-Pro`` label over a session that is actually running
        another profile.
        """
        with self._lock:
            if model:
                self._conn.execute(
                    "UPDATE sessions SET model = ?, model_profile_id = ? WHERE id = ?",
                    (str(model), str(profile_id or ""), session_id),
                )
            else:
                self._conn.execute(
                    "UPDATE sessions SET model_profile_id = ? WHERE id = ?",
                    (str(profile_id or ""), session_id),
                )
            self._conn.commit()
        return self.get_session(session_id)


    def pin_session(self, session_id: str, pinned: bool = True) -> dict | None:
        """Pin/unpin a session without changing its activity time."""
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET pinned_at = ? WHERE id = ?",
                (int(time.time()) if pinned else 0, session_id),
            )
            self._conn.commit()
        return self.get_session(session_id)


    def set_session_approval_mode(self, session_id: str, mode: str) -> dict | None:
        """Persist a per-session approval override; empty means config default."""
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET approval_mode = ? WHERE id = ?",
                (str(mode or ""), session_id),
            )
            self._conn.commit()
        return self.get_session(session_id)


    def set_session_effort_override(self, session_id: str, mode: str) -> dict | None:
        """Persist a per-session effort override; empty/auto means inherit."""
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET effort_override = ? WHERE id = ?",
                (str(mode or ""), session_id),
            )
            self._conn.commit()
        return self.get_session(session_id)

    def get_session(self, session_id: str) -> dict | None:
        """Fetch a single session dict, or None if the id is unknown."""
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
            return dict(row) if row else None


    def delete_session(self, session_id: str) -> None:
        """Remove a session and its messages/tool-events permanently."""
        with self._lock:
            # FTS rows must be deleted *before* the messages they index: the
            # old order ran the subquery after the DELETE, so it always matched
            # nothing and left orphan rows behind.
            try:
                self._conn.execute(
                    "DELETE FROM messages_fts WHERE rowid IN "
                    "(SELECT id FROM messages WHERE session_id = ?)",
                    (session_id,),
                )
                self._conn.execute(
                    "DELETE FROM sessions_fts WHERE session_id = ?", (session_id,)
                )
            except sqlite3.OperationalError:
                pass
            self._conn.execute(
                "DELETE FROM tool_events WHERE session_id = ?", (session_id,)
            )
            self._conn.execute(
                "DELETE FROM messages WHERE session_id = ?", (session_id,)
            )
            try:
                self._conn.execute(
                    "DELETE FROM token_usage WHERE session_id = ?", (session_id,)
                )
            except sqlite3.OperationalError:
                pass
            self._conn.execute("DELETE FROM sessions WHERE id = ?", (session_id,))
            self._conn.commit()


    def touch(self, session_id: str, title: str | None = None) -> None:
        """Update the session timestamp (and optionally its title)."""
        now = int(time.time())
        with self._lock:
            if title is None:
                # sessions.title is NOT NULL: a plain timestamp bump must not
                # write NULL into it.
                self._conn.execute(
                    "UPDATE sessions SET updated_at = ? WHERE id = ?",
                    (now, session_id),
                )
            else:
                self._conn.execute(
                    "UPDATE sessions SET updated_at = ?, title = ? WHERE id = ?",
                    (now, title, session_id),
                )
                self._fts_sync_title(session_id, title)
            self._conn.commit()


    def set_title(self, session_id: str, title: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET title = ? WHERE id = ?", (title, session_id)
            )
            self._fts_sync_title(session_id, title)
            self._conn.commit()


    def set_session_error(self, session_id: str, error: dict | None) -> None:
        """Persist (or clear) the latest turn failure for reload/status display."""
        payload = json.dumps(error, ensure_ascii=False) if error else ""
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET last_error = ? WHERE id = ?",
                (payload, session_id),
            )
            self._conn.commit()


    def get_session_error(self, session_id: str) -> dict | None:
        """Return the latest structured turn error, tolerating old/corrupt rows."""
        with self._lock:
            row = self._conn.execute(
                "SELECT last_error FROM sessions WHERE id = ?", (session_id,)
            ).fetchone()
        if not row:
            return None
        raw = str(row["last_error"] or "")
        if not raw:
            return None
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError):
            return None
        return parsed if isinstance(parsed, dict) else None


    def set_keywords(self, session_id: str, keywords: str) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET keywords = ? WHERE id = ?", (keywords, session_id)
            )
            self._conn.commit()


    def set_compact_from(self, session_id: str, message_id: int) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET compact_from = ? WHERE id = ?",
                (message_id, session_id),
            )
            self._conn.commit()


    def get_compact_from(self, session_id: str) -> int:
        with self._lock:
            row = self._conn.execute(
                "SELECT compact_from FROM sessions WHERE id = ?",
                (session_id,),
            ).fetchone()
            return int(row["compact_from"]) if row and row["compact_from"] else 0
