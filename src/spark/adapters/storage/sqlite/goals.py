"""goals mixin for SessionStore (behaviour unchanged)."""

from __future__ import annotations

import json
from typing import Any

from spark.adapters.storage.sqlite._surface import StoreMixinSurface


class GoalsMixin(StoreMixinSurface):
    """Methods extracted from SessionStore; relies on the store connection/lock."""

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


    def update_goal_run(
        self,
        goal_id: str,
        *,
        auto_turns: int,
        last_run_at: float,
        stop_reason: str,
        evidence: list[dict],
    ) -> None:
        """记录一轮自动续跑的元信息；不改变 status，只有用户/证据门能收尾。"""
        import json as _json

        with self._lock:
            self._conn.execute(
                """UPDATE goals SET auto_turns = ?, last_run_at = ?, stop_reason = ?,
                          evidence_json = ? WHERE id = ?""",
                (
                    max(0, int(auto_turns)),
                    float(last_run_at),
                    str(stop_reason or ""),
                    _json.dumps(evidence or [], ensure_ascii=False),
                    goal_id,
                ),
            )
            self._conn.commit()


    def list_resumable_goals(self) -> list[dict]:
        """活跃且停过（有 stop_reason）的目标：Web 启动时只提示，不自动跑。"""
        with self._lock:
            rows = self._conn.execute(
                """SELECT * FROM goals WHERE status = 'active' AND stop_reason != ''
                   ORDER BY last_run_at DESC LIMIT 20"""
            ).fetchall()
        result: list[dict] = []
        for row in rows:
            item = self._goal_row(row)
            try:
                item["evidence"] = json.loads(item.pop("evidence_json", "[]") or "[]")
            except (json.JSONDecodeError, TypeError):
                item["evidence"] = []
            result.append(item)
        return result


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

