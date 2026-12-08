"""Checkpoint mixin for SessionStore (behaviour unchanged)."""

from __future__ import annotations

import time

from spark.adapters.storage.sqlite._surface import StoreMixinSurface


class CheckpointsMixin(StoreMixinSurface):
    """Append-only checkpoint rows and nearest-point lookup for undo."""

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
