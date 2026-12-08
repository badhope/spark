"""search mixin for SessionStore (behaviour unchanged)."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid

from spark.adapters.storage.sqlite._surface import StoreMixinSurface
from spark.models import ChatMessage


class SearchMixin(StoreMixinSurface):
    """Methods extracted from SessionStore; relies on the store connection/lock."""

    @staticmethod
    def _fts_query(q: str) -> str:
        """把用户输入转成安全的 FTS5 查询：整个短语作为一个词条匹配，
        转义 FTS 特殊字符（trigram 下空格分词，短语即子串命中）。"""
        escaped = q.replace('"', '""')
        return f'"{escaped}"'

    def fork(self, session_id: str) -> dict | None:
        """从指定会话分叉出新会话：复制全部消息与工作目录，标题标注"分叉"。

        返回新会话 meta；源会话不存在返回 None。
        """
        with self._lock:
            src = self.get_session(session_id)
            if src is None:
                return None
            new_sid = uuid.uuid4().hex[:12]
            now = int(time.time())
            self._conn.execute(
                "INSERT INTO sessions (id, workdir, model, created_at, updated_at, title, keywords, forked_from, owner_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    new_sid,
                    src["workdir"],
                    src["model"],
                    now,
                    now,
                    f"{src['title']}（分叉）",
                    src.get("keywords"),
                    session_id,
                    src.get("owner_id") or "admin",
                ),
            )
            self._conn.execute(
                "INSERT INTO messages (session_id, role, content, created_at, payload_json)"
                " SELECT ?, role, content, created_at, payload_json FROM messages WHERE session_id = ?",
                (new_sid, session_id),
            )
            try:
                self._conn.execute(
                    "INSERT INTO messages_fts (rowid, content)"
                    " SELECT id, content FROM messages WHERE session_id = ? AND content != ''",
                    (new_sid,),
                )
                self._conn.execute(
                    "INSERT INTO sessions_fts (session_id, title) VALUES (?, ?)",
                    (new_sid, f"{src['title']}（分叉）"),
                )
            except sqlite3.OperationalError:
                pass
            self._conn.commit()
            return self.get_session(new_sid)


    def truncate_messages(self, session_id: str, message_id: int) -> list[ChatMessage] | None:
        """截断：删除指定消息及其后全部消息（编辑重发用）。返回剩余消息；消息不存在返回 None。"""
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM messages WHERE session_id = ? AND id = ?",
                (session_id, message_id),
            ).fetchone()
            if row is None:
                return None
            # P0：同 delete_messages_after——FTS 删除限定本会话，防止跨会话误删
            try:
                self._conn.execute(
                    "DELETE FROM messages_fts WHERE rowid IN "
                    "(SELECT id FROM messages WHERE session_id = ? AND id >= ?)",
                    (session_id, message_id),
                )
            except sqlite3.OperationalError:
                pass
            self._conn.execute(
                "DELETE FROM messages WHERE session_id = ? AND id >= ?",
                (session_id, message_id),
            )
            self._conn.execute(
                "DELETE FROM tool_events WHERE session_id = ? AND message_id >= ?",
                (session_id, message_id),
            )
            self._conn.execute(
                "DELETE FROM message_feedback WHERE session_id = ? AND message_id >= ?",
                (session_id, message_id),
            )
            self._conn.commit()
        return self.load_messages(session_id)


    def set_message_feedback(
        self, session_id: str, message_id: int, rating: str | None, comment: str = ""
    ) -> dict | None:
        """设置/切换/取消某条消息的赞踩；消息不属于会话时返回 None。"""
        if rating not in {None, "up", "down"}:
            raise ValueError("rating must be up, down or null")
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM messages WHERE session_id = ? AND id = ? AND role = 'assistant'",
                (session_id, message_id),
            ).fetchone()
            if row is None:
                return None
            if rating is None:
                self._conn.execute(
                    "DELETE FROM message_feedback WHERE session_id = ? AND message_id = ?",
                    (session_id, message_id),
                )
                self._conn.commit()
                return {"message_id": message_id, "rating": None}
            now = int(time.time())
            self._conn.execute(
                """INSERT INTO message_feedback
                     (session_id, message_id, rating, comment, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(session_id, message_id) DO UPDATE SET
                     rating = excluded.rating,
                     comment = excluded.comment,
                     updated_at = excluded.updated_at""",
                (session_id, message_id, rating, comment[:2000], now, now),
            )
            self._conn.commit()
            return {"message_id": message_id, "rating": rating, "comment": comment[:2000]}


    def list_message_feedback(self, session_id: str) -> dict[int, str]:
        """会话内所有消息的赞踩状态（message_id -> up/down）。"""
        with self._lock:
            rows = self._conn.execute(
                "SELECT message_id, rating FROM message_feedback WHERE session_id = ?",
                (session_id,),
            ).fetchall()
        return {int(row["message_id"]): str(row["rating"]) for row in rows}


    def delete_message(self, session_id: str, message_id: int) -> list[ChatMessage] | None:
        """删除单条消息（持久生效）。返回剩余消息；消息不存在返回 None。"""
        with self._lock:
            row = self._conn.execute(
                "SELECT 1 FROM messages WHERE session_id = ? AND id = ?",
                (session_id, message_id),
            ).fetchone()
            if row is None:
                return None
            self._conn.execute(
                "DELETE FROM messages WHERE session_id = ? AND id = ?",
                (session_id, message_id),
            )
            self._conn.execute(
                "DELETE FROM tool_events WHERE session_id = ? AND message_id = ?",
                (session_id, message_id),
            )
            self._conn.execute(
                "DELETE FROM message_feedback WHERE session_id = ? AND message_id = ?",
                (session_id, message_id),
            )
            try:
                self._conn.execute("DELETE FROM messages_fts WHERE rowid = ?", (message_id,))
            except sqlite3.OperationalError:
                pass
            self._conn.commit()
        return self.load_messages(session_id)


    def list_message_briefs(self, session_id: str, limit: int = 200) -> list[dict]:
        """时间轴用：消息 id/角色/预览/时间（honouring compact-from 截断）。"""
        with self._lock:
            rows = self._conn.execute(
                """SELECT id, role, content, payload_json, created_at FROM messages
                   WHERE session_id = ?
                     AND id >= COALESCE((SELECT compact_from FROM sessions WHERE id = ?), 0)
                   ORDER BY id DESC LIMIT ?""",
                (session_id, session_id, max(1, int(limit))),
            ).fetchall()
        briefs: list[dict] = []
        for row in reversed(rows):
            content = row["content"] or ""
            name = ""
            if row["role"] == "assistant" and not content.strip():
                # A turn that only requested tools has no text; without a marker
                # the timeline row renders blank, which reads as a broken entry.
                try:
                    payload = json.loads(row["payload_json"] or "{}")
                    calls = (payload.get("tool_calls") or []) if isinstance(payload, dict) else []
                except (TypeError, ValueError):
                    calls = []
                if calls:
                    names = [str(c.get("name") or "tool") for c in calls if isinstance(c, dict)]
                    content = "调用工具：" + "、".join(names)
            if row["role"] == "tool":
                # Tool rows hold the raw JSON result; the timeline is for humans,
                # so show the tool that ran rather than a wall of escaped JSON.
                try:
                    payload = json.loads(row["payload_json"] or "{}")
                    if isinstance(payload, dict):
                        name = str(payload.get("name") or "")
                except (TypeError, ValueError):
                    name = ""
            briefs.append(
                {
                    "id": int(row["id"]),
                    "role": row["role"],
                    "name": name,
                    "preview": content[:120].replace("\n", " "),
                    "created_at": int(row["created_at"]),
                }
            )
        return briefs


    def search(self, q: str, limit: int = 20) -> list[dict]:
        """会话搜索：FTS5（trigram，中文子串友好）优先，短查询回退 LIKE。

        FTS5 对 3+ 字符查询可命中任意子串并按 bm25 排序；trigram 查询
        长度小于 3 时无匹配，自动回退原 LIKE 实现。
        """
        needle = q.strip()
        if not needle:
            return []
        like = f"%{needle}%"
        rows: list[dict] = []
        fts_ok = len(needle) >= 3
        with self._lock:
            if fts_ok:
                try:
                    fts_rows = self._conn.execute(
                        """SELECT s.id, s.workdir, s.title, s.updated_at, m.content
                           FROM messages_fts mfts
                           JOIN messages m ON m.id = mfts.rowid
                           JOIN sessions s ON s.id = m.session_id
                           WHERE messages_fts MATCH ?
                           ORDER BY bm25(messages_fts) LIMIT ?""",
                        (self._fts_query(needle), limit),
                    ).fetchall()
                    title_rows = self._conn.execute(
                        """SELECT s.id, s.workdir, s.title, s.updated_at
                           FROM sessions_fts f JOIN sessions s ON s.id = f.session_id
                           WHERE sessions_fts MATCH ?
                           ORDER BY bm25(sessions_fts) LIMIT ?""",
                        (self._fts_query(needle), limit),
                    ).fetchall()
                except sqlite3.OperationalError:
                    fts_rows = []
                    title_rows = []
                    fts_ok = False
            else:
                fts_rows = []
                title_rows = []
            seen: set[str] = set()
            if fts_ok:
                for r in title_rows:
                    if r["id"] in seen:
                        continue
                    seen.add(r["id"])
                    rows.append(
                        {
                            "id": r["id"],
                            "workdir": r["workdir"],
                            "title": r["title"],
                            "updated_at": r["updated_at"],
                            "match": {"kind": "title", "snippet": r["title"]},
                        }
                    )
                for r in fts_rows:
                    if r["id"] in seen or len(rows) >= limit:
                        continue
                    seen.add(r["id"])
                    content = r["content"] or ""
                    pos = content.find(needle)
                    start = max(0, pos - 20)
                    snippet = (
                        ("…" if start > 0 else "")
                        + content[start : pos + len(needle) + 20]
                        + ("…" if start + len(needle) + 20 < len(content) else "")
                    )
                    rows.append(
                        {
                            "id": r["id"],
                            "workdir": r["workdir"],
                            "title": r["title"],
                            "updated_at": r["updated_at"],
                            "match": {"kind": "content", "snippet": snippet},
                        }
                    )
                return rows[:limit]
            # --- LIKE fallback（短查询 / FTS 不可用）---
            sessions = self._conn.execute(
                "SELECT id, workdir, title, updated_at FROM sessions"
                " WHERE title LIKE ? ORDER BY updated_at DESC LIMIT ?",
                (like, limit),
            ).fetchall()
            for r in sessions:
                rows.append(
                    {
                        "id": r["id"],
                        "workdir": r["workdir"],
                        "title": r["title"],
                        "updated_at": r["updated_at"],
                        "match": {"kind": "title", "snippet": r["title"]},
                    }
                )
            if len(rows) < limit:
                msg_rows = self._conn.execute(
                    "SELECT m.session_id, m.content, s.workdir, s.title, s.updated_at"
                    " FROM messages m JOIN sessions s ON s.id = m.session_id"
                    " WHERE m.content LIKE ? AND s.title NOT LIKE ?"
                    " ORDER BY s.updated_at DESC LIMIT ?",
                    (like, like, limit - len(rows)),
                ).fetchall()
                for r in msg_rows:
                    if r["session_id"] in seen:
                        continue
                    seen.add(r["session_id"])
                    content = r["content"] or ""
                    pos = content.find(needle)
                    start = max(0, pos - 20)
                    snippet = (
                        ("…" if start > 0 else "")
                        + content[start : pos + len(needle) + 20]
                        + ("…" if start + len(needle) + 20 < len(content) else "")
                    )
                    rows.append(
                        {
                            "id": r["session_id"],
                            "workdir": r["workdir"],
                            "title": r["title"],
                            "updated_at": r["updated_at"],
                            "match": {"kind": "content", "snippet": snippet},
                        }
                    )
        return rows[:limit]

