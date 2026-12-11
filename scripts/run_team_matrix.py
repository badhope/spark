#!/usr/bin/env python3
"""Run a reproducible team matrix over the local long-task fixtures.

Each cell invokes ``run_team_eval.py`` with a real model config.  Failed cells
are kept in the matrix report; the command exits non-zero if any cell did not
pass or did not use the team tool.  This runner never invents a score: pass@1
and per-mode aggregates are computed from the recorded cell reports.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
DEFAULT_FIXTURES = ("shop-refactor", "ledger-normalize", "textcase-refactor", "parallel-dual")


def _parse_configs(raw: list[str]) -> list[tuple[str, Path]]:
    out: list[tuple[str, Path]] = []
    for item in raw:
        label, sep, path = item.partition("=")
        if sep:
            out.append((label.strip() or Path(path).stem, Path(path).resolve()))
        else:
            p = Path(item).resolve()
            out.append((p.stem, p))
    return out


def _aggregate(cells: list[dict[str, Any]]) -> dict[str, Any]:
    groups: dict[str, list[dict[str, Any]]] = {}
    for cell in cells:
        label = f"{cell.get('config_label') or cell.get('model_config')}::{cell.get('mode')}"
        groups.setdefault(label, []).append(cell)
    summary: dict[str, Any] = {}
    for label, rows in groups.items():
        passed = sum(1 for row in rows if row.get("passed"))
        summary[label] = {
            "cells": len(rows),
            "passed": passed,
            "pass_at_1": round(passed / len(rows), 3) if rows else None,
            "team_called": sum(1 for row in rows if row.get("team_called")),
            "seconds": round(sum(float(row.get("seconds") or 0) for row in rows), 1),
            "input_tokens": sum(int((row.get("team_usage") or {}).get("input_tokens") or 0) for row in rows),
            "output_tokens": sum(int((row.get("team_usage") or {}).get("output_tokens") or 0) for row in rows),
        }
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", action="append", required=True, help="label=path or path; repeatable")
    parser.add_argument("--fixtures", default=",".join(DEFAULT_FIXTURES))
    parser.add_argument("--modes", default="sequential")
    parser.add_argument("--out-dir", default="")
    parser.add_argument("--task-timeout", type=int, default=900)
    parser.add_argument("--allow-test-changes", action="store_true")
    args = parser.parse_args()

    configs = _parse_configs(args.config)
    fixtures = [item.strip() for item in args.fixtures.split(",") if item.strip()]
    modes = [item.strip() for item in args.modes.split(",") if item.strip()]
    out_dir = Path(args.out_dir or (REPO / "docs" / "mvp" / "artifacts" / "team-eval" / f"matrix-{int(time.time())}")).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)

    cells: list[dict[str, Any]] = []
    for label, config in configs:
        for mode in modes:
            for fixture_name in fixtures:
                fixture = REPO / "evals" / "long_tasks" / fixture_name
                if not (fixture / "task.json").is_file():
                    print(f"skip missing fixture: {fixture}", file=sys.stderr)
                    continue
                cell_dir = out_dir / f"{label}-{mode}-{fixture_name}"
                cell_dir.mkdir(parents=True, exist_ok=True)
                cmd = [
                    sys.executable, str(REPO / "scripts" / "run_team_eval.py"),
                    "--fixture", str(fixture),
                    "--config", str(config),
                    "--mode", mode,
                    "--task-timeout", str(args.task_timeout),
                    "--out-dir", str(cell_dir),
                ]
                if args.allow_test_changes:
                    cmd.append("--allow-test-changes")
                print(f"==> {label} / {mode} / {fixture_name}", flush=True)
                proc = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True)
                (cell_dir / "stdout.log").write_text(proc.stdout, encoding="utf-8")
                (cell_dir / "stderr.log").write_text(proc.stderr, encoding="utf-8")
                report_path = cell_dir / "report.json"
                if report_path.is_file():
                    cell = json.loads(report_path.read_text(encoding="utf-8"))
                else:
                    cell = {
                        "task": fixture_name,
                        "mode": mode,
                        "model_config": str(config),
                        "status": "runner_error",
                        "passed": False,
                        "team_called": False,
                        "seconds": 0,
                    }
                cell["model_config"] = str(config)
                cell["config_label"] = label
                cells.append(cell)
                print(f"    {cell.get('status')} team={cell.get('team_called')} test={cell.get('final_test_exit')}", flush=True)

    summary = _aggregate(cells)
    matrix = {
        "version": 1,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "fixtures": fixtures,
        "modes": modes,
        "configs": [{"label": label, "path": str(path)} for label, path in configs],
        "cells": cells,
        "summary": summary,
    }
    (out_dir / "matrix.json").write_text(json.dumps(matrix, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(out_dir / "matrix.json"), "cells": len(cells), "summary": summary}, ensure_ascii=False))
    return 0 if cells and all(cell.get("passed") for cell in cells) else 1


if __name__ == "__main__":
    raise SystemExit(main())
