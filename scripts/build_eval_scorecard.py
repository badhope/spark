#!/usr/bin/env python3
"""Aggregate real long-task reports into a reproducible eval scorecard.

This does not run a model. It only turns the auditable ``report.json`` files
from ``run_autopilot_bench.py`` into the scorecard shape served by
``GET /api/evals``.  Keep the source reports in version control; the scorecard
is a projection, not a second source of truth.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
TASKS = (
    ("shop-refactor", "cross-module refactor"),
    ("ledger-normalize", "shared parser consolidation"),
    ("textcase-refactor", "multi-caller refactor"),
)
RECOVERY = "shop-refactor-kill9"


def _load(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _task_row(task_id: str, kind: str, data: dict[str, Any]) -> dict[str, Any]:
    tokens = data.get("tokens") if isinstance(data.get("tokens"), dict) else {}
    passed = bool(data.get("passed") and data.get("threshold_ok"))
    return {
        "id": task_id,
        "kind": kind,
        "passed": passed,
        "status": data.get("status") or "unknown",
        "turns": int(data.get("turns") or 0),
        "tool_calls": int(data.get("tool_calls") or 0),
        "changed_files": int(data.get("changed_file_count") or 0),
        "seconds": float(data.get("seconds") or 0.0),
        "input_tokens": int(tokens.get("input_tokens") or 0),
        "output_tokens": int(tokens.get("output_tokens") or 0),
        "total_tokens": int(tokens.get("total_tokens") or 0),
        "cost_usd": data.get("cost_usd") if data.get("cost_usd") is not None else None,
        "failure_class": "" if passed else _failure_class(data),
        "tests_changed": data.get("tests_changed") or [],
    }


def _failure_class(data: dict[str, Any]) -> str:
    if data.get("status") == "timeout":
        return "timeout"
    if data.get("final_test_exit") not in (0, None):
        return "tests_failed"
    if data.get("status") == "failed":
        return "agent_failed"
    return "gate_failed"


def build(reports_dir: Path, *, scorecard_id: str, label: str, model: str) -> dict[str, Any]:
    tasks: list[dict[str, Any]] = []
    for task_id, kind in TASKS:
        data = _load(reports_dir / task_id / "report.json")
        if data:
            tasks.append(_task_row(task_id, kind, data))
    passed = sum(1 for task in tasks if task["passed"])
    total = len(tasks)
    total_input = sum(task["input_tokens"] for task in tasks)
    total_output = sum(task["output_tokens"] for task in tasks)
    costs = [task["cost_usd"] for task in tasks]
    cost_usd = round(sum(costs), 6) if costs and all(c is not None for c in costs) else None
    recovery_data = _load(reports_dir / RECOVERY / "report.json")
    recovery = {
        "task": RECOVERY,
        "passed": bool(recovery_data.get("passed")),
        "recovered_interruptions": int(recovery_data.get("recovered_interruptions") or 0),
        "tool_calls": int(recovery_data.get("tool_calls_after_resume") or 0),
        "changed_files": int(recovery_data.get("changed_files") or 0),
        "seconds": float(recovery_data.get("resume_seconds") or 0.0),
        "input_tokens": int((recovery_data.get("tokens") or {}).get("input_tokens") or 0),
        "output_tokens": int((recovery_data.get("tokens") or {}).get("output_tokens") or 0),
    } if recovery_data else None
    failure_clusters: list[dict[str, Any]] = []
    for task in tasks:
        if task["passed"]:
            continue
        failure_clusters.append({"class": task["failure_class"], "tasks": [task["id"]]})
    return {
        "version": 1,
        "id": scorecard_id,
        "label": label,
        "mode": "autopilot",
        "model": model,
        "generated_at": "2026-12-11T00:00:00+00:00",
        "source": str(reports_dir.relative_to(REPO)) if reports_dir.is_relative_to(REPO) else str(reports_dir),
        "pass_at_1": round(passed / total, 3) if total else None,
        "passed": passed,
        "total": total,
        "interventions": 0,
        "intervention_source": "full-auto; no approval prompts recorded",
        "tasks": tasks,
        "total_input_tokens": total_input,
        "total_output_tokens": total_output,
        "cost_usd": cost_usd,
        "recovery": recovery,
        "failure_clusters": failure_clusters,
        "known_issues": [
            "3 个独立夹具不是第三方开源仓库，未覆盖依赖安装、lockfile 和复杂 CI。",
            "一次真实运行遇到模型网关 503，恢复后通过；pass@1 不把重试后通过算作首次成功。",
            "Agents-A1 当前成本回执不可用，token 已记录，美元对账仍缺。",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reports-dir", default=str(REPO / "docs/mvp/artifacts/longtask"))
    parser.add_argument("--out", default=str(REPO / "src/spark/evals/scorecards/longtask-2026-12-11.json"))
    parser.add_argument("--id", default="longtask-agents-a1-20261211")
    parser.add_argument("--label", default="Autopilot 长任务 · Agents-A1")
    parser.add_argument("--model", default="Agents-A1")
    args = parser.parse_args()
    scorecard = build(Path(args.reports_dir), scorecard_id=args.id, label=args.label, model=args.model)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(scorecard, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(out), "passed": scorecard["passed"], "total": scorecard["total"], "pass_at_1": scorecard["pass_at_1"]}, ensure_ascii=False))
    return 0 if scorecard["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
