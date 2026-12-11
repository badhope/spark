#!/usr/bin/env python3
"""Aggregate real Agent Teams reports into an eval scorecard.

Input is one or more ``report.json`` files written by ``run_team_eval.py``.
Failed cells are kept; pass@1 is passed / total.  This script never calls a
model and never turns a failed cell into a pass.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]


def _load(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _row(report: dict[str, Any]) -> dict[str, Any]:
    usage = report.get("team_usage") if isinstance(report.get("team_usage"), dict) else {}
    members = report.get("team_members") if isinstance(report.get("team_members"), list) else []
    return {
        "id": str(report.get("task") or ""),
        "kind": f"team {report.get('mode') or 'sequential'}",
        "passed": bool(report.get("passed")),
        "status": str(report.get("status") or "unknown"),
        "turns": 1,
        "tool_calls": int(report.get("tool_calls") or 0),
        "changed_files": int(report.get("changed_file_count") or 0),
        "seconds": float(report.get("seconds") or 0.0),
        "input_tokens": int(usage.get("input_tokens") or 0),
        "output_tokens": int(usage.get("output_tokens") or 0),
        "total_tokens": int(usage.get("input_tokens") or 0) + int(usage.get("output_tokens") or 0),
        "cost_usd": usage.get("cost_usd"),
        "failure_class": "" if report.get("passed") else (
            "team_not_used" if not report.get("team_called") else "tests_failed"
        ),
        "tests_changed": report.get("tests_changed") or [],
        "team_id": report.get("team_id"),
        "team_mode": report.get("team_mode"),
        "member_count": len(members),
        "members_ok": bool(report.get("members_ok")),
    }


def build(reports: list[Path], *, scorecard_id: str, label: str, model: str) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for path in reports:
        data = _load(path)
        if data is not None:
            rows.append(_row(data))
    passed = sum(1 for row in rows if row["passed"])
    total = len(rows)
    return {
        "version": 1,
        "id": scorecard_id,
        "label": label,
        "mode": "team",
        "model": model,
        "generated_at": "2026-12-11T00:00:00+00:00",
        "source": "docs/mvp/artifacts/team-eval",
        "pass_at_1": round(passed / total, 3) if total else None,
        "passed": passed,
        "total": total,
        "interventions": 0,
        "intervention_source": "full-auto; team lead ran without approval prompts",
        "tasks": rows,
        "total_input_tokens": sum(row["input_tokens"] for row in rows),
        "total_output_tokens": sum(row["output_tokens"] for row in rows),
        "cost_usd": None,
        "recovery": None,
        "failure_clusters": [
            {"class": row["failure_class"], "tasks": [row["id"]]}
            for row in rows if not row["passed"]
        ],
        "known_issues": [
            "这是单模型 sequential 团队试点，不是 3 任务 × 多模型 × parallel/sequential 的完整矩阵。",
            "团队账本的 cost_usd 仍可能是 0 的估算值；本卡不把美元金额当真实账单。",
            "3 个夹具不是第三方开源仓库，未覆盖依赖安装、lockfile 和复杂 CI。",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", action="append", required=True, help="team-eval report.json; repeatable")
    parser.add_argument("--out", default=str(REPO / "src/spark/evals/scorecards/team-pilot-2026-12-11.json"))
    parser.add_argument("--id", default="team-pilot-agents-a1-20261211")
    parser.add_argument("--label", default="Team 试点 · Agents-A1 · sequential")
    parser.add_argument("--model", default="Agents-A1")
    args = parser.parse_args()
    card = build([Path(p) for p in args.report], scorecard_id=args.id, label=args.label, model=args.model)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(card, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(out), "passed": card["passed"], "total": card["total"], "pass_at_1": card["pass_at_1"]}, ensure_ascii=False))
    return 0 if card["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
