"""SQLite-backed session store with WAL mode and schema migrations."""
from __future__ import annotations

import json
import sqlite3
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from spark.models import ChatMessage, ToolCall, ToolResult
from spark.textutil import tokenize


def _history_snippet(content: str, tokens: set[str], *, radius: int = 180) -> str:
    """A compact recall snippet around the first matching token."""
    low = content.lower()
    pos = -1
    for token in sorted(tokens, key=len, reverse=True):
        pos = low.find(token.lower())
        if pos >= 0:
            break
    if pos < 0:
        pos = 0
    start = max(0, pos - radius)
    end = min(len(content), pos + radius * 2)
    snippet = " ".join(content[start:end].split())
    if start > 0:
        snippet = "…" + snippet
    if end < len(content):
        snippet += "…"
    return snippet


class SessionStore:
    def __init__(self, db_path: Path | str) -> None:
        # 修复：统一用 str() 比较，避免 Path(":memory:") != ":memory:" (str) 判空失效
        db_path = (
            Path(db_path)
            if isinstance(db_path, str) and db_path != ":memory:"
            else db_path
        )
        if isinstance(db_path, Path) and str(db_path) == ":memory:":
            # Path(":memory:") 不应触发父目录创建，转回字符串统一处理
            db_path = ":memory:"
        if isinstance(db_path, Path):
            db_path.parent.mkdir(parents=True, exist_ok=True)
        self.db_path = db_path
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init()

    def _init(self) -> None:
        with self._lock:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS sessions (
                    id TEXT PRIMARY KEY,
                    workdir TEXT NOT NULL,
                    model TEXT NOT NULL,
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    last_error TEXT NOT NULL DEFAULT '',
                    archived_at INTEGER NOT NULL DEFAULT 0,
                    pinned_at INTEGER NOT NULL DEFAULT 0,
                    owner_id TEXT NOT NULL DEFAULT 'admin'
                );
                CREATE TABLE IF NOT EXISTS messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT,
                    created_at INTEGER NOT NULL,
                    payload_json TEXT,
                    FOREIGN KEY(session_id) REFERENCES sessions(id)
                );
                CREATE TABLE IF NOT EXISTS message_feedback (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    message_id INTEGER NOT NULL,
                    rating TEXT NOT NULL CHECK (rating IN ('up', 'down')),
                    comment TEXT NOT NULL DEFAULT '',
                    created_at INTEGER NOT NULL,
                    updated_at INTEGER NOT NULL,
                    UNIQUE(session_id, message_id),
                    FOREIGN KEY(session_id) REFERENCES sessions(id)
                );
                CREATE TABLE IF NOT EXISTS tool_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    message_id INTEGER,
                    name TEXT NOT NULL,
                    arguments_json TEXT NOT NULL,
                    result_json TEXT,
                    approval TEXT,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS checkpoints (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    label TEXT NOT NULL,
                    message_id INTEGER NOT NULL,
                    snapshot_json TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS bg_jobs (
                    id TEXT PRIMARY KEY,
                    command TEXT NOT NULL,
                    cwd TEXT NOT NULL,
                    started_at REAL NOT NULL,
                    finished_at REAL,
                    exit_code INTEGER,
                    output TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS goals (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    objective TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active',
                    checklist TEXT NOT NULL DEFAULT '[]',
                    note TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS token_usage (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    message_id INTEGER,
                    input_tokens INTEGER NOT NULL DEFAULT 0,
                    output_tokens INTEGER NOT NULL DEFAULT 0,
                    reasoning_tokens INTEGER NOT NULL DEFAULT 0,
                    cache_read_tokens INTEGER NOT NULL DEFAULT 0,
                    cache_write_tokens INTEGER NOT NULL DEFAULT 0,
                    total_tokens INTEGER NOT NULL DEFAULT 0,
                    cost_usd REAL,
                    model TEXT NOT NULL DEFAULT '',
                    provider TEXT NOT NULL DEFAULT '',
                    source TEXT NOT NULL DEFAULT 'estimated',
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS turn_metrics (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    data_json TEXT NOT NULL,
                    created_at INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS deliveries (
                    id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    task_id TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL DEFAULT '',
                    status TEXT NOT NULL DEFAULT 'review',
                    summary TEXT NOT NULL DEFAULT '',
                    workdir TEXT NOT NULL DEFAULT '',
                    files_json TEXT NOT NULL DEFAULT '[]',
                    tests_json TEXT NOT NULL DEFAULT '[]',
                    approvals_json TEXT NOT NULL DEFAULT '[]',
                    cost_json TEXT NOT NULL DEFAULT '{}',
                    diff_json TEXT NOT NULL DEFAULT '{}',
                    metrics_json TEXT NOT NULL DEFAULT '{}',
                    privacy_json TEXT NOT NULL DEFAULT '{}',
                    checkpoint_id INTEGER,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS automations (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    prompt TEXT NOT NULL,
                    cron TEXT NOT NULL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    workdir TEXT NOT NULL DEFAULT '',
                    created_at REAL NOT NULL,
                    last_run REAL NOT NULL DEFAULT 0,
                    next_run_at REAL NOT NULL DEFAULT 0,
                    last_status TEXT NOT NULL DEFAULT '',
                    last_session_id TEXT NOT NULL DEFAULT '',
                    last_error TEXT NOT NULL DEFAULT '',
                    skipped_count INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS agent_queue (
                    id TEXT PRIMARY KEY,
                    title TEXT NOT NULL DEFAULT '',
                    prompt TEXT NOT NULL,
                    workdir TEXT NOT NULL DEFAULT '',
                    kind TEXT NOT NULL DEFAULT 'agent',
                    options_json TEXT NOT NULL DEFAULT '{}',
                    status TEXT NOT NULL DEFAULT 'queued',
                    priority INTEGER NOT NULL DEFAULT 0,
                    attempts INTEGER NOT NULL DEFAULT 0,
                    session_id TEXT NOT NULL DEFAULT '',
                    result TEXT NOT NULL DEFAULT '',
                    error TEXT NOT NULL DEFAULT '',
                    cost_usd REAL NOT NULL DEFAULT 0,
                    created_at REAL NOT NULL,
                    started_at REAL,
                    finished_at REAL
                );
                CREATE INDEX IF NOT EXISTS idx_agent_queue_status
                    ON agent_queue(status, priority DESC, created_at ASC);
                CREATE TABLE IF NOT EXISTS agent_queue_state (
                    id INTEGER PRIMARY KEY CHECK (id = 1),
                    paused INTEGER NOT NULL DEFAULT 0
                );
                INSERT OR IGNORE INTO agent_queue_state (id, paused) VALUES (1, 0);
                """
            )
            # 已有库迁移：会话置顶时间。0 表示未置顶。
            cols = {r[1] for r in self._conn.execute("PRAGMA table_info(sessions)")}
            if "pinned_at" not in cols:
                self._conn.execute(
                    "ALTER TABLE sessions ADD COLUMN pinned_at INTEGER NOT NULL DEFAULT 0"
                )
                self._conn.commit()
            # FTS5 trigram 全文索引（中文子串检索；短查询回退 LIKE）
            # 注意：FTS5 rowid 必须是整数，sessions.id 为 TEXT，故用 UNINDEXED 列承载。
            try:
                self._conn.executescript(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts
                        USING fts5(content, tokenize='trigram');
                    CREATE VIRTUAL TABLE IF NOT EXISTS sessions_fts
                        USING fts5(session_id UNINDEXED, title, tokenize='trigram');
                    """
                )
            except sqlite3.OperationalError:
                # SQLite < 3.34 无 trigram：降级，search() 自动回退 LIKE
                self._conn.executescript(
                    """
                    CREATE VIRTUAL TABLE IF NOT EXISTS messages_fts
                        USING fts5(content);
                    CREATE VIRTUAL TABLE IF NOT EXISTS sessions_fts
                        USING fts5(session_id UNINDEXED, title);
                    """
                )
            # WAL + composite indexes: long sessions otherwise degrade to full
            # table scans on every load and pay two fsyncs per appended message.
            # 修复：用 str() 统一比较，防止 Path(":memory:") != ":memory:" 误判
            if str(self.db_path) != ":memory:":
                self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA synchronous=NORMAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.executescript(
                """
                CREATE INDEX IF NOT EXISTS idx_messages_session_id
                    ON messages(session_id, id);
                CREATE INDEX IF NOT EXISTS idx_tool_events_session_message
                    ON tool_events(session_id, message_id);
                CREATE INDEX IF NOT EXISTS idx_checkpoints_session_id
                    ON checkpoints(session_id, id);
                CREATE INDEX IF NOT EXISTS idx_turn_metrics_session_id
                    ON turn_metrics(session_id, id);
                CREATE INDEX IF NOT EXISTS idx_deliveries_session_id
                    ON deliveries(session_id, id);
                CREATE INDEX IF NOT EXISTS idx_deliveries_workdir
                    ON deliveries(workdir, updated_at DESC);
                CREATE INDEX IF NOT EXISTS idx_sessions_updated_at
                    ON sessions(updated_at DESC);
                """
            )
            # Schema version. The ad-hoc ALTERs below are idempotent, but without
            # a recorded version there is no way to tell an old database from a
            # half-migrated one — and no place to hang future migrations.
            self._migrate_schema()
            try:
                self._conn.execute(
                    "ALTER TABLE sessions ADD COLUMN compact_from INTEGER"
                )
            except sqlite3.OperationalError:
                pass
            try:
                self._conn.execute("ALTER TABLE sessions ADD COLUMN keywords TEXT")
            except sqlite3.OperationalError:
                pass
            try:
                self._conn.execute(
                    "ALTER TABLE sessions ADD COLUMN forked_from TEXT"
                )
            except sqlite3.OperationalError:
                pass
            # 存量数据一次性回填 FTS 索引（幂等）
            self._conn.executescript(
                """
                INSERT INTO messages_fts (rowid, content)
                SELECT id, content FROM messages m
                WHERE content IS NOT NULL AND content != ''
                  AND NOT EXISTS (SELECT 1 FROM messages_fts f WHERE f.rowid = m.id);
                INSERT INTO sessions_fts (session_id, title)
                SELECT id, title FROM sessions s
                WHERE NOT EXISTS (SELECT 1 FROM sessions_fts f WHERE f.session_id = s.id);
                """
            )
            self._conn.commit()

    #: Bump when a step in :meth:`_migrate_schema` is added.
    SCHEMA_VERSION = 9

    def _migrate_schema(self) -> None:
        """Record/upgrade the schema version on *this* database.

        Steps must be idempotent: an older database reports ``user_version = 0``
        and re-runs everything, which the ALTER/CREATE statements tolerate.
        """
        current = int(self._conn.execute("PRAGMA user_version").fetchone()[0])
        if current >= self.SCHEMA_VERSION:
            return
        for version, step in (
            (1, self._migrate_v1),
            (2, self._migrate_v2),
            (3, self._migrate_v3),
            (4, self._migrate_v4),
            (5, self._migrate_v5),
            (6, self._migrate_v6),
            (7, self._migrate_v7),
            (8, self._migrate_v8),
            (9, self._migrate_v9),
        ):
            if current < version:
                step()
                current = version
        self._conn.execute(f"PRAGMA user_version = {int(current)}")
        self._conn.commit()

    def _migrate_v1(self) -> None:
        """v1: the columns/indexes created by the legacy inline ALTERs.

        They are already applied above by :meth:`_init`; this hook exists so the
        version is recorded and future steps have a place to live.
        """

    def _migrate_v3(self) -> None:
        """v3: per-message up/down feedback (created in _init for fresh DBs)."""
        # The table is declared in _init(); this hook records the version for
        # existing databases and gives future feedback columns a migration home.

    def _migrate_v8(self) -> None:
        """v8: queue rows distinguish plain agent prompts from Autopilot runs."""
        for _column, ddl in (
            ("kind", "ALTER TABLE agent_queue ADD COLUMN kind TEXT NOT NULL DEFAULT 'agent'"),
            (
                "options_json",
                "ALTER TABLE agent_queue ADD COLUMN options_json TEXT NOT NULL DEFAULT '{}'",
            ),
        ):
            try:
                self._conn.execute(ddl)
            except sqlite3.OperationalError:
                # Fresh databases already create the column in _init().
                pass

    def _migrate_v9(self) -> None:
        """v9: session ownership for account-scoped histories."""
        try:
            self._conn.execute(
                "ALTER TABLE sessions ADD COLUMN owner_id TEXT NOT NULL DEFAULT 'admin'"
            )
        except sqlite3.OperationalError:
            pass
        try:
            self._conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_sessions_owner ON sessions(owner_id)"
            )
        except sqlite3.OperationalError:
            pass

    def _migrate_v4(self) -> None:
        """v4: persist the last model failure so a reload still explains it."""
        try:
            self._conn.execute(
                "ALTER TABLE sessions ADD COLUMN last_error TEXT NOT NULL DEFAULT ''"
            )
        except sqlite3.OperationalError:
            # Fresh databases already create the column in _init().
            pass

    def _migrate_v5(self) -> None:
        """v5: delivery ledger keeps the evidence it exports.

        The original table stored files/tests/approvals/cost only, while
        ``build_delivery`` returned a richer in-memory row. The next read from
        SQLite silently dropped diff_summary, metrics and the privacy receipt,
        so the Markdown export claimed "remote" for a local run. Add them as
        first-class columns instead of reconstructing them at read time.
        """
        for column, default in (
            ("diff_json", "'{}'"),
            ("metrics_json", "'{}'"),
            ("privacy_json", "'{}'"),
        ):
            try:
                self._conn.execute(
                    f"ALTER TABLE deliveries ADD COLUMN {column} TEXT NOT NULL DEFAULT {default}"
                )
            except sqlite3.OperationalError:
                pass

    def _migrate_v6(self) -> None:
        """v6: archive sessions without destroying history."""
        try:
            self._conn.execute(
                "ALTER TABLE sessions ADD COLUMN archived_at INTEGER NOT NULL DEFAULT 0"
            )
        except sqlite3.OperationalError:
            pass

    def _migrate_v7(self) -> None:
        """v7: queue rows carry the USD spent by the attempt(s) for a daily cap.

        Without a per-row number the quota would have to re-join token_usage by
        a possibly empty session_id, and retries would hide the cost of the
        failed attempt. Persist it at finish/requeue time instead.
        """
        try:
            self._conn.execute(
                "ALTER TABLE agent_queue ADD COLUMN cost_usd REAL NOT NULL DEFAULT 0"
            )
        except sqlite3.OperationalError:
            pass

    def _migrate_v2(self) -> None:
        """v2: cost-ledger columns for model/provider/cache and per-call USD."""
        for statement in (
            "ALTER TABLE token_usage ADD COLUMN cache_read_tokens INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE token_usage ADD COLUMN cache_write_tokens INTEGER NOT NULL DEFAULT 0",
            "ALTER TABLE token_usage ADD COLUMN cost_usd REAL",
            "ALTER TABLE token_usage ADD COLUMN model TEXT NOT NULL DEFAULT ''",
            "ALTER TABLE token_usage ADD COLUMN provider TEXT NOT NULL DEFAULT ''",
        ):
            try:
                self._conn.execute(statement)
            except sqlite3.OperationalError:
                # Existing DB already has the column; migration steps are idempotent.
                pass

    def backup_to(self, target: Path | str) -> Path:
        """Write a consistent snapshot of this database to *target*.

        ``VACUUM INTO`` produces a single-file copy without the ``-wal`` sidecar,
        so it is safe to take while the app is running (unlike a plain file copy).
        """
        target_path = Path(target)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        if target_path.exists():
            target_path.unlink()
        with self._lock:
            self._conn.execute("VACUUM INTO ?", (str(target_path),))
        return target_path

    def schema_version(self) -> int:
        with self._lock:
            return int(self._conn.execute("PRAGMA user_version").fetchone()[0])

    def _fts_sync_message(self, message_id: int, content: str | None) -> None:
        """Keep messages_fts aligned with the messages table (best-effort)."""
        try:
            self._conn.execute("DELETE FROM messages_fts WHERE rowid = ?", (message_id,))
            if content:
                self._conn.execute(
                    "INSERT INTO messages_fts (rowid, content) VALUES (?, ?)",
                    (message_id, content),
                )
        except sqlite3.OperationalError:
            pass

    def _fts_sync_title(self, session_id: str, title: str | None) -> None:
        """Keep sessions_fts aligned with the sessions table (best-effort)."""
        try:
            self._conn.execute(
                "DELETE FROM sessions_fts WHERE session_id = ?", (session_id,)
            )
            if title:
                self._conn.execute(
                    "INSERT INTO sessions_fts (session_id, title) VALUES (?, ?)",
                    (session_id, title),
                )
        except sqlite3.OperationalError:
            pass

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def create_session(
        self,
        workdir: Path,
        model: str,
        title: str = "untitled",
        *,
        owner_id: str = "admin",
    ) -> str:
        """Create a new session row and return its id."""
        sid = uuid.uuid4().hex[:12]
        now = int(time.time())
        with self._lock:
            self._conn.execute(
                "INSERT INTO sessions (id, workdir, model, created_at, updated_at, title, owner_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (sid, str(workdir.resolve()), model, now, now, title, str(owner_id or "admin")),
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
            "archived_at, pinned_at, owner_id FROM sessions"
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

    def pin_session(self, session_id: str, pinned: bool = True) -> dict | None:
        """Pin/unpin a session without changing its activity time."""
        with self._lock:
            self._conn.execute(
                "UPDATE sessions SET pinned_at = ? WHERE id = ?",
                (int(time.time()) if pinned else 0, session_id),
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

    # ---- checkpoints ----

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

    # ---- background jobs ----

    def upsert_bg_job(
        self, job_id: str, command: str, cwd: str, started_at: float
    ) -> None:
        with self._lock:
            self._conn.execute(
                """INSERT INTO bg_jobs (id, command, cwd, started_at, finished_at, exit_code, output)
                   VALUES (?, ?, ?, ?, NULL, NULL, '')
                   ON CONFLICT(id) DO NOTHING""",
                (job_id, command, cwd, started_at),
            )
            self._conn.commit()

    def update_bg_job(
        self,
        job_id: str,
        *,
        output: str,
        finished_at: float | None,
        exit_code: int | None,
    ) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE bg_jobs SET output = ?, finished_at = ?, exit_code = ? WHERE id = ?",
                (output, finished_at, exit_code, job_id),
            )
            self._conn.commit()

    def list_bg_jobs(self, running_only: bool = False) -> list[dict]:
        # Include `output`: callers listing jobs otherwise could not show the
        # output of a job that only exists in the store (after a restart), which
        # made `bg_list` and restart recovery disagree.
        sql = (
            "SELECT id, command, cwd, started_at, finished_at, exit_code, output "
            "FROM bg_jobs"
        )
        if running_only:
            sql += " WHERE finished_at IS NULL"
        sql += " ORDER BY started_at DESC LIMIT 50"
        with self._lock:
            rows = self._conn.execute(sql).fetchall()
            return [dict(r) for r in rows]

    def get_bg_job(self, job_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM bg_jobs WHERE id = ?", (job_id,)
            ).fetchone()
            return dict(row) if row else None

    # ------------------------------------------------------------------ goals
    # Goal 长程模式（/goal）：一个会话同时只有一个 active 目标；checklist
    # 以 JSON 存储（[{item, done, evidence}]），证据门槛由工具层把关。

    @staticmethod
    def _goal_row(row: Any) -> dict:
        data = dict(row)
        try:
            data["checklist"] = json.loads(data.get("checklist") or "[]")
        except (json.JSONDecodeError, TypeError):
            data["checklist"] = []
        return data

    def upsert_goal(self, goal: dict) -> dict:
        """创建或更新目标；checklist 以 JSON 序列化存储。返回带 checklist 的完整行。"""
        import json as _json
        import time as _time

        now = _time.time()
        with self._lock:
            self._conn.execute(
                """INSERT INTO goals (id, session_id, objective, status, checklist, note, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                     objective=excluded.objective, status=excluded.status,
                     checklist=excluded.checklist, note=excluded.note,
                     updated_at=excluded.updated_at""",
                (
                    goal["id"],
                    goal["session_id"],
                    goal["objective"],
                    goal.get("status", "active"),
                    _json.dumps(goal.get("checklist") or [], ensure_ascii=False),
                    goal.get("note", ""),
                    goal.get("created_at", now),
                    now,
                ),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM goals WHERE id = ?", (goal["id"],)
            ).fetchone()
            return self._goal_row(row)

    def get_active_goal(self, session_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM goals WHERE session_id = ? AND status = 'active' "
                "ORDER BY created_at DESC LIMIT 1",
                (session_id,),
            ).fetchone()
            return self._goal_row(row) if row else None

    def list_goals(self, session_id: str, active_only: bool = False) -> list[dict]:
        sql = "SELECT * FROM goals WHERE session_id = ?"
        if active_only:
            sql += " AND status = 'active'"
        sql += " ORDER BY created_at DESC LIMIT 50"
        with self._lock:
            rows = self._conn.execute(sql, (session_id,)).fetchall()
            return [self._goal_row(r) for r in rows]

    def close_goal(self, goal_id: str, status: str) -> dict | None:
        """终态收口（done / cancelled）；返回更新后的完整行。"""
        import time as _time

        with self._lock:
            self._conn.execute(
                "UPDATE goals SET status = ?, updated_at = ? WHERE id = ?",
                (status, _time.time(), goal_id),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM goals WHERE id = ?", (goal_id,)
            ).fetchone()
            return self._goal_row(row) if row else None

    # ---- delivery ledger（交付账本） --------------------------------------

    def save_delivery(self, delivery: dict) -> dict:
        """Create or replace one delivery ledger row."""
        now = time.time()
        delivery_id = str(delivery.get("id") or uuid.uuid4().hex)
        with self._lock:
            self._conn.execute(
                """INSERT INTO deliveries
                   (id, session_id, task_id, title, status, summary, workdir,
                    files_json, tests_json, approvals_json, cost_json,
                    diff_json, metrics_json, privacy_json,
                    checkpoint_id, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                     title=excluded.title, status=excluded.status, summary=excluded.summary,
                     files_json=excluded.files_json, tests_json=excluded.tests_json,
                     approvals_json=excluded.approvals_json, cost_json=excluded.cost_json,
                     diff_json=excluded.diff_json, metrics_json=excluded.metrics_json,
                     privacy_json=excluded.privacy_json,
                     checkpoint_id=excluded.checkpoint_id, updated_at=excluded.updated_at""",
                (
                    delivery_id,
                    str(delivery.get("session_id") or ""),
                    str(delivery.get("task_id") or ""),
                    str(delivery.get("title") or "")[:200],
                    str(delivery.get("status") or "review"),
                    str(delivery.get("summary") or "")[:4000],
                    str(delivery.get("workdir") or ""),
                    json.dumps(delivery.get("files") or [], ensure_ascii=False),
                    json.dumps(delivery.get("tests") or [], ensure_ascii=False),
                    json.dumps(delivery.get("approvals") or [], ensure_ascii=False),
                    json.dumps(delivery.get("cost") or {}, ensure_ascii=False),
                    json.dumps(delivery.get("diff_summary") or {}, ensure_ascii=False),
                    json.dumps(delivery.get("metrics") or {}, ensure_ascii=False),
                    json.dumps(delivery.get("privacy") or {}, ensure_ascii=False),
                    delivery.get("checkpoint_id"),
                    float(delivery.get("created_at") or now),
                    now,
                ),
            )
            self._conn.commit()
            row = self._conn.execute("SELECT * FROM deliveries WHERE id = ?", (delivery_id,)).fetchone()
        return self._delivery_row(row) if row else {"id": delivery_id}

    @staticmethod
    def _delivery_row(row) -> dict:
        item = dict(row)
        field_map = {
            "files_json": "files",
            "tests_json": "tests",
            "approvals_json": "approvals",
            "cost_json": "cost",
            "diff_json": "diff_summary",
            "metrics_json": "metrics",
            "privacy_json": "privacy",
        }
        for key, field in field_map.items():
            default: object = {} if key in {"cost_json", "diff_json", "metrics_json", "privacy_json"} else []
            try:
                item[field] = json.loads(item.pop(key) or "null")
            except (TypeError, ValueError):
                item[field] = default
        return item

    def list_deliveries(self, workdir: str = "", limit: int = 50) -> list[dict]:
        with self._lock:
            if workdir:
                rows = self._conn.execute(
                    "SELECT * FROM deliveries WHERE workdir = ? ORDER BY updated_at DESC LIMIT ?",
                    (workdir, max(1, int(limit))),
                ).fetchall()
            else:
                rows = self._conn.execute(
                    "SELECT * FROM deliveries ORDER BY updated_at DESC LIMIT ?",
                    (max(1, int(limit)),),
                ).fetchall()
        return [self._delivery_row(row) for row in rows]

    def get_delivery(self, delivery_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM deliveries WHERE id = ?", (delivery_id,)).fetchone()
        return self._delivery_row(row) if row else None

    # ---- turn metrics（本地延迟标尺） -------------------------------------

    def append_turn_metric(self, session_id: str, data: dict) -> None:
        """Persist one turn's local latency snapshot; never upload it."""
        payload = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            self._conn.execute(
                "INSERT INTO turn_metrics (session_id, data_json, created_at) VALUES (?, ?, ?)",
                (session_id, payload, int(time.time())),
            )
            self._conn.commit()

    def list_turn_metrics(self, session_id: str, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                """SELECT id, data_json, created_at FROM turn_metrics
                   WHERE session_id = ? ORDER BY id DESC LIMIT ?""",
                (session_id, max(1, int(limit))),
            ).fetchall()
        out = []
        for row in rows:
            try:
                data = json.loads(row["data_json"])
            except (TypeError, ValueError):
                data = {}
            out.append({"id": row["id"], "created_at": row["created_at"], "metrics": data})
        return out

    # ---- token usage audit ----

    def append_token_usage(
        self,
        session_id: str,
        message_id: int | None,
        input_tokens: int,
        output_tokens: int,
        reasoning_tokens: int = 0,
        source: str = "estimated",
        *,
        model: str = "",
        provider: str = "",
        cache_read_tokens: int = 0,
        cache_write_tokens: int = 0,
        cost_usd: float | None = None,
    ) -> None:
        """Record one LLM call's token spend and (when priced) its USD cost."""
        now = int(time.time())
        input_tokens = int(input_tokens)
        output_tokens = int(output_tokens)
        reasoning_tokens = int(reasoning_tokens)
        cache_read_tokens = int(cache_read_tokens)
        cache_write_tokens = int(cache_write_tokens)
        total = input_tokens + output_tokens + reasoning_tokens
        if cost_usd is None and model:
            cost_usd = self._estimate_cost(
                model,
                {
                    "input_tokens": input_tokens,
                    "output_tokens": output_tokens,
                    "cache_read_tokens": cache_read_tokens,
                    "cache_write_tokens": cache_write_tokens,
                },
            )
        with self._lock:
            self._conn.execute(
                """INSERT INTO token_usage
                   (session_id, message_id, input_tokens, output_tokens, reasoning_tokens,
                    cache_read_tokens, cache_write_tokens, total_tokens, cost_usd, model,
                    provider, source, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    session_id,
                    message_id,
                    input_tokens,
                    output_tokens,
                    reasoning_tokens,
                    cache_read_tokens,
                    cache_write_tokens,
                    total,
                    cost_usd,
                    model,
                    provider,
                    source,
                    now,
                ),
            )
            self._conn.commit()

    def session_token_usage(self, session_id: str, model: str | None = None) -> dict:
        """Aggregated token spend for a session, plus estimated cost when known.

        Cost is derived from the models.dev catalog; an unknown model (a local
        Ollama model, a private deployment) yields ``cost_usd=None`` rather than
        a misleading zero.
        """
        with self._lock:
            row = self._conn.execute(
                """SELECT COALESCE(SUM(input_tokens), 0) AS input_tokens,
                          COALESCE(SUM(output_tokens), 0) AS output_tokens,
                          COALESCE(SUM(reasoning_tokens), 0) AS reasoning_tokens,
                          COALESCE(SUM(cache_read_tokens), 0) AS cache_read_tokens,
                          COALESCE(SUM(cache_write_tokens), 0) AS cache_write_tokens,
                          COALESCE(SUM(total_tokens), 0) AS total_tokens,
                          COALESCE(SUM(cost_usd), 0.0) AS cost_usd,
                          COUNT(*) AS calls,
                          COUNT(cost_usd) AS priced_calls
                   FROM token_usage WHERE session_id = ?""",
                (session_id,),
            ).fetchone()
            usage = dict(row) if row else {
                "input_tokens": 0,
                "output_tokens": 0,
                "reasoning_tokens": 0,
                "cache_read_tokens": 0,
                "cache_write_tokens": 0,
                "total_tokens": 0,
                "cost_usd": 0.0,
                "calls": 0,
                "priced_calls": 0,
            }
        priced = int(usage.pop("priced_calls", 0) or 0)
        calls = int(usage.get("calls") or 0)
        # Older rows have no per-call model/cost. Fall back to the caller's
        # model for those, but keep the new per-row sum when every call is priced.
        if calls and priced == calls:
            usage["cost_usd"] = round(float(usage.get("cost_usd") or 0.0), 6)
        else:
            usage["cost_usd"] = self._estimate_cost(model, usage) if model else None
        input_tokens = int(usage.get("input_tokens") or 0)
        cache_read = int(usage.get("cache_read_tokens") or 0)
        usage["cache_hit_rate"] = (
            round(cache_read / input_tokens, 4) if input_tokens else 0.0
        )
        usage["cache_savings_tokens"] = cache_read
        return usage

    def session_usage_by_model(self, session_id: str) -> list[dict]:
        """Per-model cost breakdown for the cost panel; newest rows first."""
        with self._lock:
            rows = self._conn.execute(
                """SELECT COALESCE(NULLIF(model, ''), 'unknown') AS model,
                          COALESCE(NULLIF(provider, ''), '') AS provider,
                          COUNT(*) AS calls,
                          COALESCE(SUM(input_tokens), 0) AS input_tokens,
                          COALESCE(SUM(output_tokens), 0) AS output_tokens,
                          COALESCE(SUM(reasoning_tokens), 0) AS reasoning_tokens,
                          COALESCE(SUM(cache_read_tokens), 0) AS cache_read_tokens,
                          COALESCE(SUM(cache_write_tokens), 0) AS cache_write_tokens,
                          COALESCE(SUM(total_tokens), 0) AS total_tokens,
                          COALESCE(SUM(cost_usd), 0.0) AS cost_usd,
                          COUNT(cost_usd) AS priced_calls
                   FROM token_usage WHERE session_id = ?
                   GROUP BY model, provider ORDER BY MAX(created_at) DESC""",
                (session_id,),
            ).fetchall()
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

    @staticmethod
    def _estimate_cost(model: str | None, usage: dict) -> float | None:
        """Best-effort USD estimate; None when the catalog has no price."""
        if not model:
            return None
        try:
            from spark.config import default_home
            from spark.model_catalog import _FALLBACK_SNAPSHOT, _load_cache, estimate_cost, lookup

            # Never hit the network from a status read: prefer the on-disk cache,
            # and fall back to the bundled snapshot. A missing price simply
            # yields None; a status call must not add a 20 s HTTP timeout.
            catalog = _load_cache(default_home()) or _FALLBACK_SNAPSHOT
            provider = model.split("/", 1)[0] if "/" in model else ""
            bare_model = model.split("/", 1)[1] if "/" in model else model
            entry = lookup(catalog, provider, bare_model) if provider else None
            if entry is None:
                # Bare model names (deepseek-chat) are listed under their vendor
                # entry; search every provider for an exact model id.
                for vendor, data in (catalog or {}).items():
                    if bare_model in (data.get("models") or {}):
                        provider = vendor
                        break
            return estimate_cost(
                catalog,
                provider,
                bare_model,
                int(usage.get("input_tokens") or 0),
                int(usage.get("output_tokens") or 0),
                cache_read_tokens=int(usage.get("cache_read_tokens") or 0),
                cache_write_tokens=int(usage.get("cache_write_tokens") or 0),
            )
        except Exception:
            return None

    # ---- fork / message ops / search ----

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

    @staticmethod
    def _fts_query(q: str) -> str:
        """把用户输入转成安全的 FTS5 查询：整个短语作为一个词条匹配，
        转义 FTS 特殊字符（trigram 下空格分词，短语即子串命中）。"""
        escaped = q.replace('"', '""')
        return f'"{escaped}"'

    # ---- agent queue（空闲任务队列） ---------------------------------------

    @staticmethod
    def _queue_task(row: sqlite3.Row | dict | None) -> dict:
        """Decode one queue row; keep the raw JSON for older callers.

        ``options`` is the parsed dict; ``options_json`` stays so an external
        migration/debug tool can still see exactly what was stored.
        """
        if row is None:
            return {}
        payload = dict(row)
        raw = payload.get("options_json") or "{}"
        try:
            parsed = json.loads(raw) if isinstance(raw, str) else dict(raw)
        except (TypeError, ValueError):
            parsed = {}
        payload["options"] = parsed if isinstance(parsed, dict) else {}
        payload["kind"] = str(payload.get("kind") or "agent")
        return payload

    def enqueue_agent_task(
        self,
        prompt: str,
        *,
        title: str = "",
        workdir: str = "",
        priority: int = 0,
        kind: str = "agent",
        options: dict | None = None,
    ) -> dict:
        prompt = str(prompt or "").strip()
        if not prompt:
            raise ValueError("prompt is required")
        kind = str(kind or "agent").strip().lower()
        if kind not in {"agent", "autopilot"}:
            raise ValueError("kind must be agent or autopilot")
        task_id = uuid.uuid4().hex
        now = time.time()
        options_json = json.dumps(options or {}, ensure_ascii=False, separators=(",", ":"))
        with self._lock:
            self._conn.execute(
                """INSERT INTO agent_queue
                   (id, title, prompt, workdir, kind, options_json, status, priority, attempts, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, 'queued', ?, 0, ?)""",
                (
                    task_id,
                    str(title or "").strip()[:120],
                    prompt,
                    str(workdir or ""),
                    kind,
                    options_json,
                    int(priority),
                    now,
                ),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM agent_queue WHERE id = ?", (task_id,)
            ).fetchone()
        return self._queue_task(row) if row else {"id": task_id, "kind": kind}

    def list_agent_tasks(self, limit: int = 50) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM agent_queue ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
            return [self._queue_task(row) for row in rows]

    def claim_next_agent_task(self) -> dict | None:
        """Atomically move the highest-priority queued task to ``running``."""
        with self._lock:
            row = self._conn.execute(
                """SELECT * FROM agent_queue
                   WHERE status = 'queued'
                   ORDER BY priority DESC, created_at ASC LIMIT 1"""
            ).fetchone()
            if row is None:
                return None
            now = time.time()
            self._conn.execute(
                """UPDATE agent_queue
                   SET status = 'running', attempts = attempts + 1, started_at = ?,
                       finished_at = NULL, error = ''
                   WHERE id = ?""",
                (now, row["id"]),
            )
            self._conn.commit()
            updated = self._conn.execute(
                "SELECT * FROM agent_queue WHERE id = ?", (row["id"],)
            ).fetchone()
            return self._queue_task(updated) if updated else self._queue_task(row)

    def finish_agent_task(
        self,
        task_id: str,
        *,
        status: str,
        result: str = "",
        error: str = "",
        session_id: str = "",
        cost_usd: float = 0.0,
    ) -> None:
        with self._lock:
            self._conn.execute(
                """UPDATE agent_queue
                   SET status = ?, result = ?, error = ?, session_id = ?,
                       finished_at = ?, cost_usd = cost_usd + ? WHERE id = ?""",
                (
                    status,
                    str(result or "")[:2000],
                    str(error or "")[:500],
                    session_id,
                    time.time(),
                    round(float(cost_usd or 0.0), 6),
                    task_id,
                ),
            )
            self._conn.commit()

    def requeue_agent_task(
        self, task_id: str, error: str = "", *, cost_usd: float = 0.0
    ) -> None:
        with self._lock:
            self._conn.execute(
                """UPDATE agent_queue
                   SET status = 'queued', error = ?, started_at = NULL,
                       finished_at = NULL, cost_usd = cost_usd + ?
                   WHERE id = ?""",
                (str(error or "")[:500], round(float(cost_usd or 0.0), 6), task_id),
            )
            self._conn.commit()

    def cancel_agent_task(self, task_id: str) -> bool:
        """Cancel only a queued task; a running turn must be cancelled via /api/cancel."""
        with self._lock:
            cur = self._conn.execute(
                "UPDATE agent_queue SET status = 'cancelled', finished_at = ? WHERE id = ? AND status = 'queued'",
                (time.time(), task_id),
            )
            self._conn.commit()
            return bool(cur.rowcount)

    def recover_agent_queue(self) -> int:
        """On startup, a ``running`` row means the previous process died mid-task."""
        with self._lock:
            cur = self._conn.execute(
                "UPDATE agent_queue SET status = 'queued', started_at = NULL WHERE status = 'running'"
            )
            self._conn.commit()
            return int(cur.rowcount or 0)

    def queue_paused(self) -> bool:
        with self._lock:
            row = self._conn.execute(
                "SELECT paused FROM agent_queue_state WHERE id = 1"
            ).fetchone()
            return bool(row and row["paused"])

    def set_queue_paused(self, paused: bool) -> None:
        with self._lock:
            self._conn.execute(
                "INSERT INTO agent_queue_state (id, paused) VALUES (1, ?) "
                "ON CONFLICT(id) DO UPDATE SET paused = excluded.paused",
                (1 if paused else 0,),
            )
            self._conn.commit()

    def queue_counts(self) -> dict[str, int]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT status, COUNT(*) AS n FROM agent_queue GROUP BY status"
            ).fetchall()
        return {str(row["status"]): int(row["n"]) for row in rows}

    def queue_completed_since(self, since: float) -> int:
        """Count tasks that reached a terminal state after ``since``."""
        with self._lock:
            row = self._conn.execute(
                """SELECT COUNT(*) AS n FROM agent_queue
                   WHERE status IN ('ok', 'failed', 'cancelled')
                     AND finished_at IS NOT NULL AND finished_at >= ?""",
                (float(since),),
            ).fetchone()
        return int(row["n"] or 0) if row else 0

    def queue_cost_since(self, since: float) -> float:
        """USD spent by tasks that reached a terminal state after ``since``."""
        with self._lock:
            row = self._conn.execute(
                """SELECT COALESCE(SUM(cost_usd), 0.0) AS cost FROM agent_queue
                   WHERE status IN ('ok', 'failed', 'cancelled')
                     AND finished_at IS NOT NULL AND finished_at >= ?""",
                (float(since),),
            ).fetchone()
        return round(float(row["cost"] or 0.0), 6) if row else 0.0

    # ---- automations（定时任务） -------------------------------------------

    def list_automations(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM automations ORDER BY created_at DESC"
            ).fetchall()
        return [dict(r) for r in rows]

    def get_automation(self, automation_id: str) -> dict | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM automations WHERE id = ?", (automation_id,)
            ).fetchone()
        return dict(row) if row else None

    def upsert_automation(self, record: dict) -> None:
        """插入或整体更新一条自动化（字段集合固定，避免局部更新漏字段）。"""
        with self._lock:
            self._conn.execute(
                """INSERT INTO automations
                   (id, name, prompt, cron, enabled, workdir, created_at, last_run,
                    next_run_at, last_status, last_session_id, last_error, skipped_count)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT(id) DO UPDATE SET
                     name=excluded.name, prompt=excluded.prompt, cron=excluded.cron,
                     enabled=excluded.enabled, workdir=excluded.workdir,
                     last_run=excluded.last_run, next_run_at=excluded.next_run_at,
                     last_status=excluded.last_status,
                     last_session_id=excluded.last_session_id,
                     last_error=excluded.last_error,
                     skipped_count=excluded.skipped_count""",
                (
                    record["id"], record["name"], record["prompt"], record["cron"],
                    int(bool(record.get("enabled", True))), record.get("workdir", ""),
                    record.get("created_at", 0), record.get("last_run", 0),
                    record.get("next_run_at", 0), record.get("last_status", ""),
                    record.get("last_session_id", ""), record.get("last_error", ""),
                    int(record.get("skipped_count", 0)),
                ),
            )
            self._conn.commit()

    def delete_automation(self, automation_id: str) -> bool:
        with self._lock:
            cur = self._conn.execute(
                "DELETE FROM automations WHERE id = ?", (automation_id,)
            )
            self._conn.commit()
            return cur.rowcount > 0

    def update_automation_schedule(
        self, automation_id: str, *, last_run: float, next_run_at: float
    ) -> None:
        with self._lock:
            self._conn.execute(
                "UPDATE automations SET last_run = ?, next_run_at = ? WHERE id = ?",
                (last_run, next_run_at, automation_id),
            )
            self._conn.commit()

    def mark_automation_result(
        self,
        automation_id: str,
        *,
        status: str,
        session_id: str = "",
        error: str = "",
        skipped: bool = False,
    ) -> None:
        with self._lock:
            if skipped:
                self._conn.execute(
                    """UPDATE automations
                       SET last_status = ?, skipped_count = skipped_count + 1
                       WHERE id = ?""",
                    (status, automation_id),
                )
            else:
                self._conn.execute(
                    """UPDATE automations
                       SET last_status = ?, last_session_id = ?, last_error = ?
                       WHERE id = ?""",
                    (status, session_id, error[:500], automation_id),
                )
            self._conn.commit()
