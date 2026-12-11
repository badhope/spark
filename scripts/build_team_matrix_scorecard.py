#!/usr/bin/env python3
"""Aggregate a ``run_team_matrix.py`` matrix into one auditable scorecard.

The matrix is the source of truth: every cell keeps its model label, mode and
task id.  This script never re-runs a model and never turns a failed cell into
a pass.  A matrix with only one model or only sequential cells is still marked
as a partial matrix in ``known_issues`` instead of being called complete.
"""
from __future__ import annotations

import argparse
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]


def _usage(cell: dict[str, Any]) -> dict[str, Any]:
    value = cell.get("team_usage")
    return value if isinstance(value, dict) else {}


def _row(cell: dict[str, Any]) -> dict[str, Any]:
    usage = _usage(cell)
    label = str(cell.get("config_label") or cell.get("model_config") or "unknown")
    mode = str(cell.get("mode") or "unknown")
    task = str(cell.get("task") or "unknown")
    passed = bool(cell.get("passed"))
    members = cell.get("team_members") if isinstance(cell.get("team_members"), list) else []
    failure = ""
    if not passed:
        failure = "team_not_used" if not cell.get("team_called") else "tests_failed"
    return {
        "id": f"{label} / {mode} / {task}",
        "kind": f"team {mode} · {label}",
        "passed": passed,
        "status": str(cell.get("status") or "unknown"),
        "turns": 1,
        "tool_calls": int(cell.get("tool_calls") or 0),
        "changed_files": int(cell.get("changed_file_count") or 0),
        "seconds": float(cell.get("seconds") or 0.0),
        "input_tokens": int(usage.get("input_tokens") or 0),
        "output_tokens": int(usage.get("output_tokens") or 0),
        "total_tokens": int(usage.get("input_tokens") or 0) + int(usage.get("output_tokens") or 0),
        "cost_usd": usage.get("cost_usd"),
        "failure_class": failure,
        "tests_changed": cell.get("tests_changed") or [],
        "team_id": cell.get("team_id"),
        "team_mode": cell.get("team_mode"),
        "member_count": len(members),
        "members_ok": bool(cell.get("members_ok")),
        "model": label,
    }


def build(matrix: dict[str, Any], *, scorecard_id: str, label: str) -> dict[str, Any]:
    cells = matrix.get("cells") if isinstance(matrix.get("cells"), list) else []
    rows = [_row(cell) for cell in cells if isinstance(cell, dict)]
    passed = sum(1 for row in rows if row["passed"])
    total = len(rows)
    models = sorted({row["model"] for row in rows})
    modes = sorted({str(cell.get("mode") or "unknown") for cell in cells if isinstance(cell, dict)})
    breakdown: dict[str, dict[str, Any]] = defaultdict(lambda: {"cells": 0, "passed": 0, "pass_at_1": None})
    for row in rows:
        key = f"{row['model']}::{row['team_mode'] or row['kind'].split(' · ')[0]}"
        bucket = breakdown[key]
        bucket["cells"] += 1
        bucket["passed"] += 1 if row["passed"] else 0
        bucket["pass_at_1"] = round(bucket["passed"] / bucket["cells"], 3)
    known = []
    if len(models) < 2:
        known.append("矩阵只有一个模型，不能当作多模型结论。")
    if "parallel" not in modes:
        known.append("矩阵没有 parallel 真实单元，parallel 路径仍未验证。")
    if total == 0:
        known.append("矩阵没有有效单元。")
    known.append("受控夹具不是第三方开源仓库，未覆盖依赖安装、lockfile 和复杂 CI。")
    known.append("cost_usd 是估算字段，不是 provider 真实账单。")
    return {
        "version": 1,
        "id": scorecard_id,
        "label": label,
        "mode": "team-matrix",
        "model": " + ".join(models) if models else "unknown",
        "generated_at": "2026-12-11T00:00:00+00:00",
        "source": "docs/mvp/artifacts/team-eval",
        "pass_at_1": round(passed / total, 3) if total else None,
        "passed": passed,
        "total": total,
        "interventions": 0,
        "intervention_source": "full-auto; matrix runner had no approval prompts",
        "tasks": rows,
        "total_input_tokens": sum(row["input_tokens"] for row in rows),
        "total_output_tokens": sum(row["output_tokens"] for row in rows),
        "cost_usd": None,
        "recovery": None,
        "failure_clusters": [
            {"class": row["failure_class"], "tasks": [row["id"]]}
            for row in rows if not row["passed"]
        ],
        "models": models,
        "modes": modes,
        "breakdown": dict(sorted(breakdown.items())),
        "known_issues": known,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--matrix", action="append", required=True, help="matrix.json from run_team_matrix.py; repeatable")
    parser.add_argument("--out", default=str(REPO / "src/spark/evals/scorecards/team-matrix-2026-12-11.json"))
    parser.add_argument("--id", default="team-matrix-agents-20261211")
    parser.add_argument("--label", default="Team 矩阵 · 多模型 · sequential/parallel")
    args = parser.parse_args()
    cells: list[dict[str, Any]] = []
    for raw in args.matrix:
        part = json.loads(Path(raw).read_text(encoding="utf-8"))
        cells.extend(part.get("cells") or [])
    matrix = {"cells": cells}
    card = build(matrix, scorecard_id=args.id, label=args.label)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(card, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"out": str(out), "passed": card["passed"], "total": card["total"], "pass_at_1": card["pass_at_1"], "models": card["models"], "modes": card["modes"]}, ensure_ascii=False))
    return 0 if card["total"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
