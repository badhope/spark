"""schema mixin for SessionStore (behaviour unchanged)."""

from __future__ import annotations

import sqlite3
from pathlib import Path

from spark.adapters.storage.sqlite._surface import StoreMixinSurface


class SchemaMixin(StoreMixinSurface):
    """Schema and migration methods."""

    SCHEMA_VERSION = 16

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
                    owner_id TEXT NOT NULL DEFAULT 'admin',
                    model_profile_id TEXT NOT NULL DEFAULT '',
                    approval_mode TEXT NOT NULL DEFAULT '',
                    effort_override TEXT NOT NULL DEFAULT ''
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
                    last_run_at REAL NOT NULL DEFAULT 0,
                    stop_reason TEXT NOT NULL DEFAULT '',
                    evidence_json TEXT NOT NULL DEFAULT '[]',
                    auto_turns INTEGER NOT NULL DEFAULT 0,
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
                    profile_id TEXT NOT NULL DEFAULT '',
                    fallback_from TEXT NOT NULL DEFAULT '',
                    latency_ms INTEGER NOT NULL DEFAULT 0,
                    ttft_ms INTEGER NOT NULL DEFAULT 0,
                    effort TEXT NOT NULL DEFAULT '',
                    effort_reason TEXT NOT NULL DEFAULT '',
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
            (10, self._migrate_v10),
            (11, self._migrate_v11),
            (12, self._migrate_v12),
            (13, self._migrate_v13),
            (14, self._migrate_v14),
            (15, self._migrate_v15),
            (16, self._migrate_v16),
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


    def _migrate_v10(self) -> None:
        """v10: bind sessions to a model profile and record the real call chain."""
        for _table, _column, ddl in (
            (
                "sessions",
                "model_profile_id",
                "ALTER TABLE sessions ADD COLUMN model_profile_id TEXT NOT NULL DEFAULT ''",
            ),
            (
                "token_usage",
                "profile_id",
                "ALTER TABLE token_usage ADD COLUMN profile_id TEXT NOT NULL DEFAULT ''",
            ),
            (
                "token_usage",
                "fallback_from",
                "ALTER TABLE token_usage ADD COLUMN fallback_from TEXT NOT NULL DEFAULT ''",
            ),
            (
                "token_usage",
                "latency_ms",
                "ALTER TABLE token_usage ADD COLUMN latency_ms INTEGER NOT NULL DEFAULT 0",
            ),
        ):
            try:
                self._conn.execute(ddl)
            except sqlite3.OperationalError:
                # Fresh databases already create the column in _init().
                pass


    def _migrate_v11(self) -> None:
        """v11: per-session approval mode override (empty = config default)."""
        try:
            self._conn.execute(
                "ALTER TABLE sessions ADD COLUMN approval_mode TEXT NOT NULL DEFAULT ''"
            )
        except sqlite3.OperationalError:
            # Fresh databases already create the column in _init().
            pass


    def _migrate_v12(self) -> None:
        """v12: per-session reasoning effort (empty = auto, inherits base)."""
        try:
            self._conn.execute(
                "ALTER TABLE sessions ADD COLUMN effort_override TEXT NOT NULL DEFAULT ''"
            )
        except sqlite3.OperationalError:
            # Fresh databases already create the column in _init().
            pass


    def _migrate_v13(self) -> None:
        """v13: remember which effort produced each token_usage row."""
        try:
            self._conn.execute(
                "ALTER TABLE token_usage ADD COLUMN effort TEXT NOT NULL DEFAULT ''"
            )
        except sqlite3.OperationalError:
            # Fresh databases already create the column in _init().
            pass


    def _migrate_v14(self) -> None:
        """v14: remember why that effort was picked."""
        try:
            self._conn.execute(
                "ALTER TABLE token_usage ADD COLUMN effort_reason TEXT NOT NULL DEFAULT ''"
            )
        except sqlite3.OperationalError:
            # Fresh databases already create the column in _init().
            pass


    def _migrate_v15(self) -> None:
        """v15: record first-token latency per call for the model scoreboard.

        ``latency_ms`` is the whole stream, so it cannot answer "how long until
        the user sees something". TTFT is the number the Phase 2 latency gate
        is written against; store it beside the call rather than recomputing.
        """
        try:
            self._conn.execute(
                "ALTER TABLE token_usage ADD COLUMN ttft_ms INTEGER NOT NULL DEFAULT 0"
            )
        except sqlite3.OperationalError:
            # Fresh databases already create the column in _init().
            pass


    def _migrate_v16(self) -> None:
        """v16: let a goal explain, after a restart, why it is not running.

        Without these columns the Web UI could only say "active", which reads
        like "still working" even when the loop had stopped on budget.
        """
        for column, ddl in (
            ("last_run_at", "REAL NOT NULL DEFAULT 0"),
            ("stop_reason", "TEXT NOT NULL DEFAULT ''"),
            ("evidence_json", "TEXT NOT NULL DEFAULT '[]'"),
            ("auto_turns", "INTEGER NOT NULL DEFAULT 0"),
        ):
            try:
                self._conn.execute(f"ALTER TABLE goals ADD COLUMN {column} {ddl}")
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

