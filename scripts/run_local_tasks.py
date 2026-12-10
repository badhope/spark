#!/usr/bin/env python3
"""Run the 10 local fixtures with a real local GGUF and record pass + wall time.

每个任务复制到 ``/tmp`` 的独立目录，避免污染仓库；执行 ``spark exec`` 后
再用任务自带的 ``test_command`` 判定，不采信模型自述。
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def run_task(task_dir: Path, cfg: str, timeout: float) -> dict:
    meta = json.loads((task_dir / "task.json").read_text(encoding="utf-8"))
    work = Path("/tmp") / f"local-task-{meta['id']}"
    if work.exists():
        shutil.rmtree(work)
    shutil.copytree(task_dir, work)
    prompt = (
        f"{meta['prompt']} 修改后用 `{meta['test_command']}` 验证，"
        "只改必要文件，不要新建无关文件。"
    )
    env = {"PYTHONPATH": str(REPO / "src"), "PATH": "/usr/local/bin:/usr/bin:/bin"}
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
        "output_tail": output,
        "test_tail": (test.stdout or test.stderr)[-500:],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", required=True)
    parser.add_argument("--tasks", default=str(REPO / "evals/local_tasks"))
    parser.add_argument("--timeout", type=float, default=180.0)
    parser.add_argument("--json-out", default="")
    args = parser.parse_args()
    root = Path(args.tasks)
    rows = []
    candidates = [root] if (root / "task.json").is_file() else sorted(p for p in root.iterdir() if p.is_dir())
    for task_dir in candidates:
        row = run_task(task_dir, args.config, args.timeout)
        rows.append(row)
        print(
            f"{row['task']}: {row['seconds']}s tests={'PASS' if row['tests_passed'] else 'FAIL'}"
            + (" TIMEOUT" if row["timed_out"] else "")
        )
    ok = [r for r in rows if r["tests_passed"]]
    under = [r for r in ok if r["seconds"] <= 60]
    report = {
        "version": 1,
        "model_config": args.config,
        "tasks": len(rows),
        "passed": len(ok),
        "passed_under_60s": len(under),
        "median_seconds": sorted(r["seconds"] for r in rows)[len(rows) // 2],
        "rows": rows,
    }
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("tasks", "passed", "passed_under_60s", "median_seconds")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
