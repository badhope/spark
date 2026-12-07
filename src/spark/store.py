"""SQLite-backed session store with WAL mode and schema migrations."""
from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from spark.adapters.storage.sqlite.checkpoints import CheckpointsMixin
from spark.adapters.storage.sqlite.deliveries import DeliveriesMixin
from spark.adapters.storage.sqlite.goals import GoalsMixin
from spark.adapters.storage.sqlite.messages import MessagesMixin
from spark.adapters.storage.sqlite.queue import QueueMixin
from spark.adapters.storage.sqlite.schema import SchemaMixin
from spark.adapters.storage.sqlite.search import SearchMixin
from spark.adapters.storage.sqlite.sessions import SessionsMixin
from spark.adapters.storage.sqlite.usage import UsageMixin


class SessionStore(
    SchemaMixin,
    SessionsMixin,
    MessagesMixin,
    CheckpointsMixin,
    GoalsMixin,
    DeliveriesMixin,
    UsageMixin,
    SearchMixin,
    QueueMixin,
):
    """SQLite-backed session store; method groups live in mixin modules."""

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
