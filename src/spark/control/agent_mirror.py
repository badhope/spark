"""SQLite -> Postgres mirror for W5 agent state.

This is deliberately a small, idempotent poller rather than an ORM write hook:
SQLite stays the local source of truth during the observation window, and the
same code can be run once (`--once`) or continuously (`--watch`). Every row has
a stable key, so retries and overlapping runs are harmless.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sqlite3
import sys
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import psycopg

DEFAULT_TENANT = "default"


def _pg_url(url: str) -> str:
    return url.replace("postgresql+psycopg://", "postgresql://")


def _ts(value: Any) -> datetime:
    return datetime.fromtimestamp(float(value or 0), timezone.utc)


def _clean(value: Any) -> str:
    return str(value or "").replace("\x00", "\ufffd")


def _sha(rows: list[Any]) -> str:
    return hashlib.sha256(
        json.dumps(rows, ensure_ascii=False, sort_keys=True, default=str).encode()
    ).hexdigest()


@dataclass
class MirrorResult:
    sessions: int = 0
    messages: int = 0
    queue: int = 0


def mirror_once(sqlite_path: Path, pg_url: str, tenant: str = DEFAULT_TENANT) -> MirrorResult:
    sqlite_path = Path(sqlite_path)
    if not sqlite_path.is_file():
        return MirrorResult()
    src = sqlite3.connect(sqlite_path, timeout=5)
    src.row_factory = sqlite3.Row
    if not src.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sessions'"
    ).fetchone():
        src.close()
        return MirrorResult()
    result = MirrorResult()
    try:
        sessions = [dict(r) for r in src.execute("SELECT * FROM sessions").fetchall()]
        messages = [dict(r) for r in src.execute("SELECT * FROM messages").fetchall()]
        queue = [dict(r) for r in src.execute("SELECT * FROM agent_queue").fetchall()]
        usage = {
            str(r["session_id"]): r
            for r in src.execute(
                "SELECT session_id, SUM(input_tokens) AS input_tokens, "
                "SUM(output_tokens) AS output_tokens, SUM(cost_usd) AS cost_usd "
                "FROM token_usage GROUP BY session_id"
            ).fetchall()
        }
    finally:
        src.close()

    with psycopg.connect(_pg_url(pg_url), autocommit=False) as db:
        db.execute(
            "INSERT INTO tenants (id, slug, name, status, created_at, updated_at) "
            "VALUES (%s, %s, %s, 'active', now(), now()) "
            "ON CONFLICT (id) DO NOTHING",
            (tenant, tenant, tenant),
        )
        session_ids = [str(row["id"]) for row in sessions]
        if session_ids:
            db.execute(
                "DELETE FROM agent_sessions WHERE tenant_id=%s AND NOT (id = ANY(%s))",
                (tenant, session_ids),
            )
            db.execute(
                "DELETE FROM agent_messages WHERE session_id = ANY(%s)",
                (session_ids,),
            )
            db.execute("DELETE FROM agent_queue_mirror WHERE tenant_id=%s", (tenant,))
        else:
            db.execute("DELETE FROM agent_sessions WHERE tenant_id=%s", (tenant,))
            db.execute("DELETE FROM agent_queue_mirror WHERE tenant_id=%s", (tenant,))
        for row in sessions:
            u = usage.get(str(row["id"]))
            db.execute(
                """INSERT INTO agent_sessions
                   (id, tenant_id, owner_id, workdir, model, title, status,
                    lease_owner, lease_until, last_seen_at,
                    input_tokens, output_tokens, cost_usd, created_at, updated_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,'',NULL,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (id) DO UPDATE SET
                     owner_id=excluded.owner_id, workdir=excluded.workdir,
                     model=excluded.model, title=excluded.title, status=excluded.status,
                     last_seen_at=excluded.last_seen_at,
                     input_tokens=excluded.input_tokens,
                     output_tokens=excluded.output_tokens, cost_usd=excluded.cost_usd,
                     updated_at=excluded.updated_at""",
                (
                    str(row["id"]),
                    tenant,
                    str(row.get("owner_id") or ""),
                    _clean(row.get("workdir")),
                    _clean(row.get("model")),
                    _clean(row.get("title")),
                    "archived" if int(row.get("archived_at") or 0) else "active",
                    _ts(row.get("updated_at")),
                    int(u["input_tokens"] or 0) if u else 0,
                    int(u["output_tokens"] or 0) if u else 0,
                    float(u["cost_usd"] or 0) if u else 0.0,
                    _ts(row.get("created_at")),
                    _ts(row.get("updated_at")),
                ),
            )
            result.sessions += 1
        for row in messages:
            db.execute(
                """INSERT INTO agent_messages
                   (session_id, local_id, role, content, payload_json, created_at)
                   VALUES (%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (session_id, local_id) DO UPDATE SET
                     role=excluded.role, content=excluded.content,
                     payload_json=excluded.payload_json, created_at=excluded.created_at""",
                (
                    str(row["session_id"]),
                    int(row["id"]),
                    _clean(row.get("role")),
                    _clean(row.get("content")),
                    _clean(row.get("payload_json")),
                    _ts(row.get("created_at")),
                ),
            )
            result.messages += 1
        for row in queue:
            db.execute(
                """INSERT INTO agent_queue_mirror
                   (id, tenant_id, title, prompt, status, priority, attempts,
                    session_id, result, error, created_at, updated_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                   ON CONFLICT (id) DO UPDATE SET
                     title=excluded.title, prompt=excluded.prompt, status=excluded.status,
                     priority=excluded.priority, attempts=excluded.attempts,
                     session_id=excluded.session_id, result=excluded.result,
                     error=excluded.error, updated_at=excluded.updated_at""",
                (
                    str(row["id"]),
                    tenant,
                    _clean(row.get("title")),
                    _clean(row.get("prompt")),
                    _clean(row.get("status") or "queued"),
                    int(row.get("priority") or 0),
                    int(row.get("attempts") or 0),
                    _clean(row.get("session_id")),
                    _clean(row.get("result")),
                    _clean(row.get("error")),
                    _ts(row.get("created_at")),
                    _ts(row.get("finished_at") or row.get("started_at") or row.get("created_at")),
                ),
            )
            result.queue += 1
        db.commit()
    return result


def snapshot(sqlite_path: Path, pg_url: str, tenant: str = DEFAULT_TENANT) -> dict:
    """Return comparable local/remote counts and digests for reconcile."""
    sqlite_path = Path(sqlite_path)
    if not sqlite_path.is_file():
        return {
            "sessions": {"local": 0, "remote": 0, "digest_equal": True},
            "messages": {"local": 0, "remote": 0, "digest_equal": True},
            "queue": {"local": 0, "remote": 0, "digest_equal": True},
            "diff": 0,
        }
    src = sqlite3.connect(sqlite_path, timeout=5)
    src.row_factory = sqlite3.Row
    if not src.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name='sessions'"
    ).fetchone():
        src.close()
        return {
            "sessions": {"local": 0, "remote": 0, "digest_equal": True},
            "messages": {"local": 0, "remote": 0, "digest_equal": True},
            "queue": {"local": 0, "remote": 0, "digest_equal": True},
            "diff": 0,
        }
    local_sessions = [
        (str(r["id"]), str(r["title"] or ""), str(r["model"] or ""))
        for r in src.execute("SELECT * FROM sessions ORDER BY id")
    ]
    local_messages = [
        (str(r["session_id"]), int(r["id"]), str(r["role"] or ""))
        for r in src.execute("SELECT * FROM messages ORDER BY session_id, id")
    ]
    local_queue = [
        (str(r["id"]), str(r["status"] or ""), int(r["attempts"] or 0))
        for r in src.execute("SELECT * FROM agent_queue ORDER BY id")
    ]
    src.close()
    with psycopg.connect(_pg_url(pg_url), autocommit=True) as db:
        remote_sessions = list(
            db.execute(
                "SELECT id, title, model FROM agent_sessions WHERE tenant_id=%s ORDER BY id",
                (tenant,),
            ).fetchall()
        )
        remote_messages = list(
            db.execute(
                "SELECT session_id, local_id, role FROM agent_messages "
                "WHERE session_id IN (SELECT id FROM agent_sessions WHERE tenant_id=%s) "
                "ORDER BY session_id, local_id",
                (tenant,),
            ).fetchall()
        )
        remote_queue = list(
            db.execute(
                "SELECT id, status, attempts FROM agent_queue_mirror "
                "WHERE tenant_id=%s ORDER BY id",
                (tenant,),
            ).fetchall()
        )
    return {
        "sessions": {
            "local": len(local_sessions),
            "remote": len(remote_sessions),
            "digest_equal": _sha(local_sessions[: len(remote_sessions)]) == _sha(remote_sessions),
            "local_digest": _sha(local_sessions),
            "remote_digest": _sha(remote_sessions),
        },
        "messages": {
            "local": len(local_messages),
            "remote": len(remote_messages),
            "digest_equal": _sha(local_messages) == _sha(remote_messages),
        },
        "queue": {
            "local": len(local_queue),
            "remote": len(remote_queue),
            "digest_equal": _sha(local_queue) == _sha(remote_queue),
        },
        "diff": int(
            len(local_sessions) != len(remote_sessions)
            or _sha(local_sessions) != _sha(remote_sessions)
            or len(local_messages) != len(remote_messages)
            or _sha(local_messages) != _sha(remote_messages)
            or len(local_queue) != len(remote_queue)
            or _sha(local_queue) != _sha(remote_queue)
        ),
    }


def record_run(pg_url: str, tenant: str, report: dict) -> None:
    with psycopg.connect(_pg_url(pg_url), autocommit=True) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS agent_reconcile_runs ("
            "id BIGSERIAL PRIMARY KEY, tenant_id TEXT NOT NULL, "
            "ran_at TIMESTAMPTZ NOT NULL DEFAULT now(), diff INTEGER NOT NULL, "
            "report JSONB NOT NULL)"
        )
        db.execute(
            "INSERT INTO agent_reconcile_runs (tenant_id, diff, report) VALUES (%s, %s, %s::jsonb)",
            (tenant, report["diff"], json.dumps(report, ensure_ascii=False)),
        )


def window_ok(pg_url: str, hours: int, tenant: str = DEFAULT_TENANT) -> tuple[bool, str]:
    with psycopg.connect(_pg_url(pg_url), autocommit=True) as db:
        row = db.execute(
            "SELECT count(*), min(ran_at), max(ran_at), "
            "sum(diff) FROM agent_reconcile_runs WHERE tenant_id=%s "
            "AND ran_at >= now() - (%s || ' hours')::interval",
            (tenant, hours),
        ).fetchone()
    count, first, last, diffs = row or (0, None, None, 0)
    if not count:
        return False, "no reconcile runs yet"
    if int(diffs or 0):
        return False, f"{int(diffs)} diff(s) inside window"
    if first and last:
        covered = (last - first).total_seconds()
        if covered >= hours * 3600 - 60:
            return True, f"{count} runs, 0 diff, window covered {covered:.0f}s"
        return False, f"{count} runs, 0 diff, window not covered yet ({covered:.0f}s)"
    return False, "reconcile window has no complete runs"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="W5 SQLite -> Postgres mirror/reconcile")
    parser.add_argument("--sqlite", default="~/.spark/sessions.db")
    parser.add_argument("--pg", default="postgresql://spark:spark@127.0.0.1:5432/spark_test")
    parser.add_argument("--tenant", default=DEFAULT_TENANT)
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--watch", type=float, default=0, help="seconds between mirror runs")
    parser.add_argument("--window", type=int, default=0, help="hours to verify; 0 skips")
    args = parser.parse_args(argv)
    sqlite_path = Path(args.sqlite).expanduser()
    if args.window:
        ok, reason = window_ok(args.pg, args.window, args.tenant)
        sys.stdout.write(json.dumps({"ok": ok, "reason": reason}) + "\n")
        return 0 if ok else 2
    while True:
        result = mirror_once(sqlite_path, args.pg, args.tenant)
        report = snapshot(sqlite_path, args.pg, args.tenant)
        record_run(args.pg, args.tenant, report)
        sys.stdout.write(json.dumps({"mirrored": result.__dict__, "diff": report["diff"]}) + "\n")
        if args.once:
            return 0 if report["diff"] == 0 else 2
        time.sleep(max(args.watch, 1.0))


if __name__ == "__main__":
    raise SystemExit(main())
