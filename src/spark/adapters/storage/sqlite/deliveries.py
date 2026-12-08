"""deliveries mixin for SessionStore (behaviour unchanged)."""

from __future__ import annotations

import json
import time
import uuid

from spark.adapters.storage.sqlite._surface import StoreMixinSurface


class DeliveriesMixin(StoreMixinSurface):
    """Methods extracted from SessionStore; relies on the store connection/lock."""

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

