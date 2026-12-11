#!/usr/bin/env python3
"""Run one independent-repo Autopilot benchmark and record auditable metrics.

The fixture is copied to a throwaway workdir, committed as a git baseline, and
driven through the real ``spark autopilot`` CLI.  The report deliberately uses
the runner's state file (not the model's closing text) for turn/tool counts,
then re-runs the fixture's test command as an independent final check.
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _run(cmd: list[str], cwd: Path, env: dict[str, str], timeout: float) -> subprocess.CompletedProcess:
    return subprocess.run(
        cmd,
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def _git(workdir: Path, *args: str) -> str:
    proc = _run(["git", *args], workdir, {"PATH": "/usr/local/bin:/usr/bin:/bin"}, 30)
    return (proc.stdout or "") + (proc.stderr or "")


def _prepare_workdir(fixture: Path, workdir: Path) -> None:
    if workdir.exists():
        shutil.rmtree(workdir)
    shutil.copytree(fixture, workdir)
    for cache in workdir.rglob("__pycache__"):
        shutil.rmtree(cache, ignore_errors=True)
    _git(workdir, "init", "-q")
    _git(workdir, "config", "user.email", "bench@example.test")
    _git(workdir, "config", "user.name", "Bench")
    _git(workdir, "add", ".")
    _git(workdir, "commit", "-qm", "baseline")


def _changed_files(workdir: Path) -> list[str]:
    tracked = _git(workdir, "diff", "--name-only", "HEAD").splitlines()
    untracked = _git(workdir, "ls-files", "--others", "--exclude-standard").splitlines()
    names = {
        line.strip()
        for line in [*tracked, *untracked]
        if line.strip()
        and not line.startswith(".spark/")
        and "__pycache__" not in line
        and ".pytest_cache" not in line
        and ".mypy_cache" not in line
        and ".ruff_cache" not in line
    }
    return sorted(names)


def _token_usage(session_id: str, db: Path) -> dict[str, int | float | None]:
    if not session_id or not db.is_file():
        return {
            "calls": None,
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "cost_usd": None,
            "priced_calls": None,
        }
    try:
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
            row = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(input_tokens),0), "
                "COALESCE(SUM(output_tokens),0), COALESCE(SUM(total_tokens),0), "
                "COALESCE(SUM(cost_usd),0.0), COUNT(cost_usd) "
                "FROM token_usage WHERE session_id=?",
                (session_id,),
            ).fetchone()
    except sqlite3.Error:
        return {
            "calls": None,
            "input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "cost_usd": None,
            "priced_calls": None,
        }
    return {
        "calls": int(row[0]),
        "input_tokens": int(row[1]),
        "output_tokens": int(row[2]),
        "total_tokens": int(row[3]),
        "cost_usd": round(float(row[4] or 0.0), 6),
        "priced_calls": int(row[5] or 0),
    }


def _last_state(state_path: Path) -> dict:
    try:
        return json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", required=True, help="fixture directory containing task.json")
    parser.add_argument("--config", required=True, help="Spark TOML config with a real model")
    parser.add_argument("--workdir", default="", help="throwaway workdir; default /tmp/spark-longtask-<id>")
    parser.add_argument("--out-dir", default="", help="directory for ndjson/state/report")
    parser.add_argument("--max-turns", type=int, default=8)
    parser.add_argument("--turn-timeout", type=int, default=240)
    parser.add_argument("--task-timeout", type=int, default=1200)
    parser.add_argument("--test-timeout", type=int, default=120)
    parser.add_argument("--max-cost-usd", type=float, default=2.0)
    parser.add_argument("--min-tool-calls", type=int, default=20)
    parser.add_argument("--min-files", type=int, default=3)
    parser.add_argument(
        "--allow-test-changes",
        action="store_true",
        help="permit tests/ changes when the task explicitly asks for new regression tests",
    )
    parser.add_argument("--token-db", default=str(Path.home() / ".spark" / "sessions.db"))
    parser.add_argument("--keep-workdir", action="store_true")
    args = parser.parse_args()

    fixture = Path(args.fixture).resolve()
    meta = json.loads((fixture / "task.json").read_text(encoding="utf-8"))
    task_id = str(meta["id"])
    prompt = str(meta["prompt"])
    test_command = str(meta.get("test_command") or "python -m pytest -q")
    workdir = Path(args.workdir or f"/tmp/spark-longtask-{task_id}").resolve()
    out_dir = Path(args.out_dir or REPO / "docs" / "mvp" / "artifacts" / "longtask" / task_id).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    _prepare_workdir(fixture, workdir)

    ndjson = out_dir / "run.ndjson"
    state_path = out_dir / "state.json"
    env = {
        "PYTHONPATH": str(REPO / "src"),
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": str(Path.home()),
    }
    cmd = [
        sys.executable,
        "-m",
        "spark",
        "autopilot",
        prompt,
        "--workdir",
        str(workdir),
        "--config",
        args.config,
        "--max-turns",
        str(args.max_turns),
        "--turn-timeout",
        str(args.turn_timeout),
        "--task-timeout",
        str(args.task_timeout),
        "--test-timeout",
        str(args.test_timeout),
        "--max-cost-usd",
        str(args.max_cost_usd),
        "--state-out",
        str(state_path),
        "--json",
    ]
    started = time.monotonic()
    timed_out = False
    proc: subprocess.CompletedProcess | None = None
    try:
        proc = _run(cmd, workdir, env, args.task_timeout + 120)
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        stdout = exc.stdout.decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode() if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        proc = subprocess.CompletedProcess(cmd, 124, stdout=stdout, stderr=stderr)
    elapsed = round(time.monotonic() - started, 1)
    ndjson.write_text(proc.stdout or "", encoding="utf-8")
    (out_dir / "stderr.log").write_text(proc.stderr or "", encoding="utf-8")

    state = _last_state(state_path)
    history = state.get("history") or []
    tool_calls = sum(int(h.get("tool_calls") or 0) for h in history)
    turns = len([h for h in history if h.get("turn")])
    changed = _changed_files(workdir)
    tests_changed = [p for p in changed if p == "tests" or p.startswith("tests/")]
    # Keep the fixture's declared command intact: it may contain an
    # environment assignment (``PYTHONPATH=src python -m pytest``), which
    # ``split()`` would try to execute as a program name.
    test = subprocess.run(
        test_command,
        shell=True,
        cwd=workdir,
        capture_output=True,
        text=True,
        timeout=args.test_timeout + 30,
    )
    tokens = _token_usage(str(state.get("session_id") or ""), Path(args.token_db))
    priced = int(tokens.get("priced_calls") or 0)
    calls = int(tokens.get("calls") or 0)
    cost_usd = (
        round(float(tokens.get("cost_usd") or 0.0), 6)
        if calls and priced == calls
        else None
    )
    if args.max_cost_usd <= 0:
        budget_ok: bool | None = True
        budget_status = "unlimited"
    elif cost_usd is None:
        budget_ok = None
        budget_status = "unpriced"
    elif cost_usd <= args.max_cost_usd:
        budget_ok = True
        budget_status = "within"
    else:
        budget_ok = False
        budget_status = "over"
    passed = state.get("status") == "passed" and bool(state.get("last_test_ok"))
    threshold_ok = (
        passed
        and tool_calls >= args.min_tool_calls
        and len(changed) >= args.min_files
        and (args.allow_test_changes or not tests_changed)
        and test.returncode == 0
        and not timed_out
    )
    report = {
        "task": task_id,
        "fixture": str(fixture),
        "workdir": str(workdir),
        "model_config": args.config,
        "status": state.get("status") or ("timeout" if timed_out else "unknown"),
        "passed": passed,
        "threshold_ok": threshold_ok,
        "turns": turns,
        "tool_calls": tool_calls,
        "changed_files": changed,
        "changed_file_count": len(changed),
        "tests_changed": tests_changed,
        "seconds": elapsed,
        "exit_code": proc.returncode,
        "test_command": test_command,
        "final_test_exit": test.returncode,
        "session_id": state.get("session_id"),
        "tokens": tokens,
        "cost_usd": cost_usd,
        "cost_source": (
            "models.dev" if cost_usd is not None else "unpriced"
        ),
        "max_cost_usd": args.max_cost_usd,
        "budget_ok": budget_ok,
        "budget_status": budget_status,
        "last_test_ok": state.get("last_test_ok"),
        "state_path": str(state_path),
        "ndjson_path": str(ndjson),
    }
    (out_dir / "report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(json.dumps(report, ensure_ascii=False))
    if not args.keep_workdir:
        shutil.rmtree(workdir, ignore_errors=True)
    return 0 if threshold_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
