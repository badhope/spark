#!/usr/bin/env python3
"""Run the 10 local fixtures with a real local GGUF and record pass + wall time.

每个任务复制到 ``/tmp`` 的独立目录，避免污染仓库；执行 ``spark exec`` 后
再用任务自带的 ``test_command`` 判定，不采信模型自述。
"""

from __future__ import annotations

import argparse
import json
import shutil
import sqlite3
import subprocess
import sys
import time
import tomllib
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _config_meta(path: str) -> tuple[str, int | None]:
    try:
        data = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return "", None
    provider = data.get("provider") if isinstance(data.get("provider"), dict) else {}
    agent = data.get("agent") if isinstance(data.get("agent"), dict) else {}
    rounds = agent.get("max_tool_rounds")
    return str(provider.get("model") or ""), int(rounds) if isinstance(rounds, int) else None


def _token_mark(db: str | None) -> int | None:
    if not db or not Path(db).is_file():
        return None
    try:
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
            row = conn.execute("SELECT COALESCE(MAX(id), 0) FROM token_usage").fetchone()
        return int(row[0]) if row else None
    except sqlite3.Error:
        return None


def _token_delta(db: str | None, mark: int | None) -> dict:
    if not db or mark is None:
        return {"input_tokens": None, "output_tokens": None, "token_calls": None}
    try:
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
            row = conn.execute(
                "SELECT COUNT(*), COALESCE(SUM(input_tokens), 0), "
                "COALESCE(SUM(output_tokens), 0) FROM token_usage WHERE id > ?",
                (mark,),
            ).fetchone()
    except sqlite3.Error:
        return {"input_tokens": None, "output_tokens": None, "token_calls": None}
    return {"input_tokens": int(row[1]), "output_tokens": int(row[2]), "token_calls": int(row[0])}


def _load_baseline(path: str) -> dict:
    if not path:
        return {}
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return {
            str(row.get("task")): row for row in data.get("rows", []) if row.get("tests_passed")
        }
    except Exception:
        return {}


def run_task(task_dir: Path, cfg: str, timeout: float, token_db: str | None = None) -> dict:
    meta = json.loads((task_dir / "task.json").read_text(encoding="utf-8"))
    work = Path("/tmp") / f"local-task-{meta['id']}"
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(task_dir, work)
    prompt = (
        f"{meta['prompt']} 修改后用 `{meta['test_command']}` 验证，只改必要文件，不要新建无关文件。"
    )
    env = {"PYTHONPATH": str(REPO / "src"), "PATH": "/usr/local/bin:/usr/bin:/bin"}
    token_mark = _token_mark(token_db)
    started = time.monotonic()
    try:
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "spark",
                "exec",
                prompt,
                "--config",
                cfg,
                "--workdir",
                str(work),
                "--approval",
                "full-auto",
                "--sandbox-mode",
                "workspace",
            ],
            cwd=work,
            env=env,
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        timed_out = False
        output = (proc.stdout or "")[-2000:]
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        output = str(exc)[-1000:]
    elapsed = round(time.monotonic() - started, 1)
    tokens = _token_delta(token_db, token_mark)
    test = subprocess.run(
        meta["test_command"].split(),
        cwd=work,
        capture_output=True,
        text=True,
        timeout=120,
    )
    return {
        "task": meta["id"],
        "seconds": elapsed,
        "timed_out": timed_out,
        "tests_passed": test.returncode == 0,
        "spark_exit": 124 if timed_out else proc.returncode,
        **tokens,
        "output_tail": output,
        "test_tail": (test.stdout or test.stderr)[-500:],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--tasks", default=str(REPO / "evals/local_tasks"))
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--json-out", default="")
    parser.add_argument("--token-db", default=str(Path.home() / ".spark" / "sessions.db"))
    parser.add_argument("--max-input-per-task", type=int, default=0)
    parser.add_argument(
        "--baseline-report",
        default="",
        help="上一轮同任务/同模型报告；按任务比较成功任务 input token",
    )
    args = parser.parse_args()
    root = Path(args.tasks)
    rows = []
    model, max_rounds = _config_meta(args.config)
    candidates = (
        [root]
        if (root / "task.json").is_file()
        else sorted(p for p in root.iterdir() if p.is_dir())
    )
    for task_dir in candidates:
        row = run_task(task_dir, args.config, args.timeout, args.token_db)
        rows.append(row)
        print(
            f"{row['task']}: {row['seconds']}s tests={'PASS' if row['tests_passed'] else 'FAIL'}"
            + (" TIMEOUT" if row["timed_out"] else "")
        )
    ok = [r for r in rows if r["tests_passed"]]
    under = [r for r in ok if r["seconds"] <= 60]
    measured = [r for r in ok if r.get("input_tokens") is not None]
    success_input = sum(int(r["input_tokens"]) for r in measured)
    report_input_per_task = round(success_input / len(measured), 1) if measured else None
    baseline = _load_baseline(args.baseline_report)
    baseline_passed = None
    if args.baseline_report:
        try:
            baseline_passed = json.loads(Path(args.baseline_report).read_text(encoding="utf-8")).get("passed")
        except Exception:
            baseline_passed = None
    pass_regression = bool(baseline_passed is not None and len(ok) < int(baseline_passed))
    absolute_violations = [
        r
        for r in ok
        if args.max_input_per_task
        and r.get("input_tokens") is not None
        and int(r["input_tokens"]) > args.max_input_per_task
    ]
    relative_violations = []
    for row in ok:
        base = baseline.get(str(row["task"]))
        if not base or base.get("input_tokens") in (None, "") or row.get("input_tokens") is None:
            continue
        if int(row["input_tokens"]) > int(base["input_tokens"]) * 1.15:
            relative_violations.append(row["task"])
    baseline_per_task = None
    if baseline:
        vals = [
            int(r["input_tokens"]) for r in baseline.values() if r.get("input_tokens") is not None
        ]
        baseline_per_task = round(sum(vals) / len(vals), 1) if vals else None
    aggregate_violation = bool(
        baseline_per_task
        and report_input_per_task
        and report_input_per_task > baseline_per_task * 1.15
    )
    violations = sorted({*[r["task"] for r in absolute_violations], *relative_violations})
    report = {
        "version": 3,
        "model_config": args.config,
        "model": model,
        "max_tool_rounds": max_rounds,
        "tasks": len(rows),
        "passed": len(ok),
        "passed_under_60s": len(under),
        "median_seconds": sorted(r["seconds"] for r in rows)[len(rows) // 2],
        "token_measured_tasks": len(measured),
        "success_input_tokens": success_input,
        "input_tokens_per_passed_task": report_input_per_task,
        "token_gate": {
            "max_input_per_task": args.max_input_per_task or None,
            "baseline_report": args.baseline_report or None,
            "baseline_passed": baseline_passed,
            "pass_regression": pass_regression,
            "baseline_input_per_task": baseline_per_task,
            "relative_limit": "baseline * 1.15",
            "absolute_violations": [r["task"] for r in absolute_violations],
            "relative_violations": relative_violations,
            "aggregate_violation": aggregate_violation,
            "violations": violations,
        },
        "rows": rows,
    }
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
    print(
        json.dumps(
            {
                k: report[k]
                for k in (
                    "tasks",
                    "passed",
                    "passed_under_60s",
                    "median_seconds",
                    "input_tokens_per_passed_task",
                )
            },
            ensure_ascii=False,
        )
    )
    if violations or aggregate_violation or pass_regression:
        print(
            f"token gate failed: tasks={violations or 'none'}, "
            f"aggregate={report_input_per_task} vs baseline={baseline_per_task}, "
            f"passed={len(ok)} vs baseline={baseline_passed}",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
