"""sessions mixin for SessionStore (behaviour unchanged)."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any

from spark.adapters.storage.sqlite._util import _history_snippet
from spark.models import ChatMessage, ToolCall, ToolResult
from spark.textutil import tokenize


class SessionsMixin:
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


    def append_message(self, session_id: str, message: ChatMessage) -> int:
        """Persist a message and bump the session timestamp; return the new row id."""
        now = int(time.time())
        payload = {
            "tool_calls": [c.model_dump() for c in message.tool_calls]
            if message.tool_calls
            else None,
            "tool_call_id": message.tool_call_id,
            "name": message.name,
            "images": [i.model_dump() for i in message.images]
            if message.images
            else None,
            "tool_ok": message.tool_ok,
            "tool_approval": message.tool_approval,
        }
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO messages (session_id, role, content, created_at, payload_json) VALUES (?, ?, ?, ?, ?)",
                (session_id, message.role, message.content, now, json.dumps(payload)),
            )
            last_id = int(cur.lastrowid or 0)
            # 自动标题：首个 user 消息取前 24 字，替代 "untitled"（与会话搜索的标题命中配套）
            retitled = False
            if message.role == "user" and message.content:
                retitled = (
                    self._conn.execute(
                        "UPDATE sessions SET title = ? WHERE id = ? AND title = 'untitled'",
                        (message.content.strip()[:24], session_id),
                    ).rowcount
                    > 0
                )
            self._fts_sync_message(last_id, message.content)
            # 只有真的改过标题才同步 FTS。此前无条件写入消息前 24 字，把用户
            # 手改的标题在索引里覆盖掉——标题命中因此永远搜不到自定义标题。
            if retitled and message.content:
                self._fts_sync_title(session_id, message.content.strip()[:24])
            # The message and its session timestamp must land together, otherwise a
            # crash between the two commits leaves a message with stale ordering.
            self._conn.execute(
                "UPDATE sessions SET updated_at = ? WHERE id = ?", (now, session_id)
            )
            self._conn.commit()
        return last_id


    def append_tool_event(
        self,
        session_id: str,
        message_id: int | None,
        name: str,
        arguments: dict,
        result: ToolResult | None,
        approval: str | None,
    ) -> None:
        """Record one tool invocation (name, arguments, result, approval)."""
        now = int(time.time())
        with self._lock:
            self._conn.execute(
                """INSERT INTO tool_events
                   (session_id, message_id, name, arguments_json, result_json, approval, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    session_id,
                    message_id,
                    name,
                    json.dumps(arguments),
                    json.dumps(result.model_dump()) if result else None,
                    approval,
                    now,
                ),
            )
            self._conn.commit()


    def latest_tool_event_id(self, session_id: str) -> int:
        """Id of the newest tool event, or 0 for a session with no tools."""
        with self._lock:
            row = self._conn.execute(
                "SELECT MAX(id) FROM tool_events WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        return int(row[0] or 0) if row else 0


    def list_tool_events(self, session_id: str, limit: int = 500) -> list[dict]:
        """Newest ``limit`` tool invocations, returned oldest first for export/audit."""
        with self._lock:
            rows = self._conn.execute(
                """SELECT id, message_id, name, arguments_json, result_json, approval, created_at
                   FROM tool_events WHERE session_id = ? ORDER BY id DESC LIMIT ?""",
                (session_id, max(1, int(limit))),
            ).fetchall()
        # Keep the public "oldest first" contract while bounding the window to
        # the newest rows: a 500-event window must not mean the first 500.
        rows = list(reversed(rows))
        result: list[dict] = []
        for row in rows:
            item = dict(row)
            item["cost_usd"] = (
                round(float(item.get("cost_usd") or 0.0), 6)
                if int(item.get("priced_calls") or 0) > 0
                else None
            )
            item.pop("priced_calls", None)
            result.append(item)
        return result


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


    def load_message_ids(self, session_id: str) -> list[int]:
        """Row ids of exactly the messages :meth:`load_messages` would return.

        Compaction needs this to store the cursor as *the id of the first
        retained message*; the in-memory history and the table must be index
        aligned for that to be safe, so the caller compares lengths.
        """
        with self._lock:
            rows = self._conn.execute(
                """SELECT id FROM messages
                   WHERE session_id = ?
                     AND id >= COALESCE((SELECT compact_from FROM sessions WHERE id = ?), 0)
                   ORDER BY id""",
                (session_id, session_id),
            ).fetchall()
        return [int(row["id"]) for row in rows]


    def load_messages(self, session_id: str) -> list[ChatMessage]:
        """Return messages for a session, honouring the compact-from cut-off."""
        with self._lock:
            rows = self._conn.execute(
                """SELECT id, role, content, payload_json FROM messages
                   WHERE session_id = ?
                     AND id >= COALESCE((SELECT compact_from FROM sessions WHERE id = ?), 0)
                   ORDER BY id""",
                (session_id, session_id),
            ).fetchall()
        messages: list[ChatMessage] = []
        for row in rows:
            payload = json.loads(row["payload_json"] or "{}")
            # 修复：json.loads 可能解析出 list/str/number，需校验为 dict 才可 .get()
            if not isinstance(payload, dict):
                payload = {}
            tool_calls = None
            if payload.get("tool_calls"):
                tool_calls = [ToolCall.model_validate(c) for c in payload["tool_calls"]]
            images = None
            if payload.get("images"):
                from spark.models import ImageRef

                images = [ImageRef.model_validate(i) for i in payload["images"]]
            messages.append(
                ChatMessage(
                    role=row["role"],
                    content=row["content"],
                    tool_calls=tool_calls,
                    tool_call_id=payload.get("tool_call_id"),
                    name=payload.get("name"),
                    images=images,
                    tool_ok=payload.get("tool_ok"),
                    tool_approval=str(payload.get("tool_approval") or ""),
                )
            )
        return messages


    def search_session_history(
        self,
        session_id: str,
        query: str,
        *,
        limit: int = 3,
        before_id: int | None = None,
        max_scan: int = 500,
    ) -> list[dict[str, Any]]:
        """Search messages older than the compaction cursor for recall.

        This is intentionally session-local and lexical: after compaction the
        summary is the anchor, but a later question can still point at a
        concrete old detail (file path, error string, decision). We scan a
        bounded window of rows before ``compact_from`` and rank by token
        overlap, so it works without a new index/table and stays cheap.
        """
        needle = (query or "").strip()
        if not needle:
            return []
        q_tokens = {t for t in tokenize(needle) if len(t) >= 2}
        if not q_tokens:
            return []
        sql = (
            "SELECT id, role, content FROM messages "
            "WHERE session_id = ? AND role != 'summary' "
            "AND (? IS NULL OR id < ?) "
            "ORDER BY id DESC LIMIT ?"
        )
        with self._lock:
            rows = self._conn.execute(
                sql,
                (session_id, before_id, before_id, max(1, min(int(max_scan), 2000))),
            ).fetchall()
        scored: list[tuple[float, dict[str, Any]]] = []
        needle_low = needle.lower()
        for row in rows:
            # 旧消息可能是超大工具输出；只取前 8k 字符做匹配，避免每轮压缩
            # 回填都去 tokenize 几百条巨型文本。
            content = str(row["content"] or "")[:8000]
            if not content:
                continue
            toks = {t for t in tokenize(content) if len(t) >= 2}
            overlap = q_tokens & toks
            if not overlap:
                continue
            score = len(overlap) / max(1, min(len(q_tokens), 12))
            if needle_low in content.lower():
                score += 0.5
            scored.append(
                (
                    score,
                    {
                        "id": int(row["id"]),
                        "role": str(row["role"]),
                        "content": content,
                        "snippet": _history_snippet(content, overlap),
                        "score": round(score, 4),
                    },
                )
            )
        scored.sort(key=lambda item: (-item[0], -item[1]["id"]))
        return [item for _, item in scored[: max(1, min(int(limit), 10))]]


    def add_checkpoint(
        self, session_id: str, label: str, message_id: int, snapshot_json: str
    ) -> int:
        now = int(time.time())
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO checkpoints (session_id, label, message_id, snapshot_json, created_at) VALUES (?, ?, ?, ?, ?)",
                (session_id, label, message_id, snapshot_json, now),
            )
            self._conn.commit()
            return int(cur.lastrowid or 0)


    def list_checkpoints(self, session_id: str) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT id, label, message_id, created_at FROM checkpoints WHERE session_id = ? ORDER BY id DESC LIMIT 50",
                (session_id,),
            ).fetchall()
            return [dict(r) for r in rows]


    def get_checkpoint(self, session_id: str, checkpoint_id: int) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM checkpoints WHERE session_id = ? AND id = ?",
                (session_id, checkpoint_id),
            ).fetchone()
            return dict(row) if row else None


    def nearest_checkpoint_at_or_before(
        self, session_id: str, message_id: int
    ) -> dict | None:
        """Latest checkpoint whose message_id <= *message_id*.

        Message-level undo needs the file state as it was **before** the message
        being undone, so the checkpoint to restore is the one written at (or
        before) that message — not the newest one.
        """
        with self._lock:
            row = self._conn.execute(
                """SELECT * FROM checkpoints
                   WHERE session_id = ? AND message_id <= ?
                   ORDER BY message_id DESC, id DESC LIMIT 1""",
                (session_id, message_id),
            ).fetchone()
            return dict(row) if row else None


    def delete_messages_after(self, session_id: str, message_id: int) -> int:
        """Delete messages with id > message_id (and their tool events). Returns removed count."""
        with self._lock:
            # P0：FTS rowid 是全库自增的 messages.id，删除必须限定本会话的消息 id，
            # 否则单库多会话时会连带删掉其他会话消息的搜索索引。
            # 先删 FTS（子查询引用 messages），再删 messages 本体。
            try:
                self._conn.execute(
                    "DELETE FROM messages_fts WHERE rowid IN "
                    "(SELECT id FROM messages WHERE session_id = ? AND id > ?)",
                    (session_id, message_id),
                )
            except sqlite3.OperationalError:
                pass
            cur = self._conn.execute(
                "DELETE FROM messages WHERE session_id = ? AND id > ?",
                (session_id, message_id),
            )
            removed = cur.rowcount
            self._conn.execute(
                "DELETE FROM tool_events WHERE session_id = ? AND message_id > ?",
                (session_id, message_id),
            )
            self._conn.commit()
        return removed

