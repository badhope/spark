"""The benchmark report must distinguish priced cost from a silent zero."""

from __future__ import annotations

import importlib.util
import sqlite3
from pathlib import Path


def _bench():
    path = Path(__file__).resolve().parents[1] / "scripts" / "run_autopilot_bench.py"
    spec = importlib.util.spec_from_file_location("run_autopilot_bench", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_token_usage_reports_priced_and_unpriced_calls(tmp_path: Path) -> None:
    db = tmp_path / "sessions.db"
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE token_usage (session_id TEXT, input_tokens INTEGER, "
            "output_tokens INTEGER, total_tokens INTEGER, cost_usd REAL)"
        )
        conn.execute(
            "INSERT INTO token_usage VALUES ('s', 100, 20, 120, 0.0012)"
        )
        conn.execute(
            "INSERT INTO token_usage VALUES ('s', 50, 10, 60, NULL)"
        )
    usage = _bench()._token_usage("s", db)
    assert usage == {
        "calls": 2,
        "input_tokens": 150,
        "output_tokens": 30,
        "total_tokens": 180,
        "cost_usd": 0.0012,
        "priced_calls": 1,
    }


def test_token_usage_missing_db_is_explicitly_unknown(tmp_path: Path) -> None:
    usage = _bench()._token_usage("s", tmp_path / "missing.db")
    assert usage["calls"] is None
    assert usage["cost_usd"] is None
    assert usage["priced_calls"] is None
