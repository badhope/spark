"""Reconcile SQLite agent state with Postgres.

Examples:
  scripts/reconcile.py --once
  scripts/reconcile.py --watch 10            # near-real-time mirror
  scripts/reconcile.py --window 72
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from spark.control.agent_mirror import main  # noqa: E402

if __name__ == "__main__":
    raise SystemExit(main())
