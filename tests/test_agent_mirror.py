"""W5 mirror contract: a SQLite session/message set reaches Postgres byte-for-byte."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from spark.control.agent_mirror import mirror_once, snapshot
from spark.models import ChatMessage
from spark.store import SessionStore

PG = os.environ.get("SPARK_TEST_POSTGRES_URL", "")


@pytest.mark.skipif(not PG, reason="SPARK_TEST_POSTGRES_URL is not set")
def test_sqlite_to_postgres_mirror_is_exact(tmp_path: Path) -> None:
    db_path = tmp_path / "sessions.db"
    store = SessionStore(db_path)
    sid = store.create_session(tmp_path, "mock-model", "mirror")
    store.append_message(sid, ChatMessage(role="user", content="hello"))
    store.append_message(sid, ChatMessage(role="assistant", content="world"))
    mirror_once(db_path, PG, "mirror-tenant")
    report = snapshot(db_path, PG, "mirror-tenant")
    assert report["diff"] == 0
    assert report["sessions"]["local"] == report["sessions"]["remote"] == 1
    assert report["messages"]["local"] == report["messages"]["remote"] == 2
