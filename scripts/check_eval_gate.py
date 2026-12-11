#!/usr/bin/env python3
"""Release gate for eval scorecards.

This is deliberately a data check, not a model run.  It rejects missing,
empty, or under-threshold cards and can require a recovery sample.  Use it in
CI/release scripts before shipping an Agent capability claim.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any


def check(
    card: dict[str, Any],
    *,
    min_pass_at_1: float = 1.0,
    require_team: bool = False,
    require_recovery: bool = False,
) -> list[str]:
    errors: list[str] = []
    total = int(card.get("total") or 0)
    passed = int(card.get("passed") or 0)
    rate = card.get("pass_at_1")
    if total <= 0:
        errors.append("scorecard has no eval cells")
    if rate is None:
        errors.append("pass_at_1 is missing")
    elif float(rate) < min_pass_at_1:
        errors.append(f"pass@1 {float(rate):.3f} < required {min_pass_at_1:.3f}")
    if passed > total:
        errors.append("passed is greater than total")
    if require_team:
        modes = {str(task.get("kind") or "") for task in card.get("tasks", []) if isinstance(task, dict)}
        if not any(kind.startswith("team") for kind in modes):
            errors.append("no team task in scorecard")
    if require_recovery:
        recovery = card.get("recovery")
        if not isinstance(recovery, dict) or not recovery.get("passed"):
            errors.append("no passed recovery sample")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scorecard", required=True)
    parser.add_argument("--min-pass-at-1", type=float, default=1.0)
    parser.add_argument("--require-team", action="store_true")
    parser.add_argument("--require-recovery", action="store_true")
    args = parser.parse_args()
    data = json.loads(Path(args.scorecard).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        print("scorecard is not an object")
        return 1
    errors = check(
        data,
        min_pass_at_1=args.min_pass_at_1,
        require_team=args.require_team,
        require_recovery=args.require_recovery,
    )
    if errors:
        print("eval gate failed:")
        for error in errors:
            print(f"- {error}")
        return 1
    print(
        f"eval gate passed: {data.get('passed')}/{data.get('total')} "
        f"pass@1={data.get('pass_at_1')}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
