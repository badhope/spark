"""queue mixin for SessionStore (behaviour unchanged)."""

from __future__ import annotations

import json
import sqlite3
import time
import uuid

from spark.adapters.storage.sqlite._surface import StoreMixinSurface


class QueueMixin(StoreMixinSurface):
    """Methods extracted from SessionStore; relies on the store connection/lock."""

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

