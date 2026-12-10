#!/usr/bin/env python3
"""Measure first-turn context tokens for the 10 local tasks, two configs.

对比的是「Phase 1 默认（仓库地图常开）」与「Phase 2 本地优化（关仓库地图 +
更短历史预算）」。这里量的是**送进模型的上下文字符/估算 token**，不是账单；
报告里会明确标注口径，避免把“省了上下文”说成“省了钱”。
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from spark.config import SparkConfig
from spark.core.context import build_context
from spark.models import ChatMessage


def measure(task_dir: Path, *, repo_map: bool) -> dict:
    meta = json.loads((task_dir / "task.json").read_text(encoding="utf-8"))
    cfg = SparkConfig()
    cfg.context.repo_map_enabled = repo_map
    cfg.agent.chat_only = False
    history = [ChatMessage(role="user", content=meta["prompt"])]
    built = build_context(workdir=task_dir, cfg=cfg, history=history)
    text = "\n".join((m.content or "") for m in built.messages)
    return {
        "task": meta["id"],
        "chars": len(text),
        "messages": len(built.messages),
        "system_chars": len((built.messages[0].content or "") if built.messages else ""),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tasks", default="evals/local_tasks")
    parser.add_argument("--json-out", default="")
    args = parser.parse_args()
    root = Path(args.tasks)
    rows = []
    for task_dir in sorted(p for p in root.iterdir() if p.is_dir()):
        baseline = measure(task_dir, repo_map=True)
        optimized = measure(task_dir, repo_map=False)
        rows.append({"baseline": baseline, "optimized": optimized})
    base_total = sum(r["baseline"]["chars"] for r in rows)
    opt_total = sum(r["optimized"]["chars"] for r in rows)
    report = {
        "version": 1,
        "metric": "first_turn_context_chars",
        "note": "字符数口径，不是账单 token；同一任务、同一提示，仅切换 repo_map 开关。",
        "tasks": len(rows),
        "baseline_chars": base_total,
        "optimized_chars": opt_total,
        "reduction_pct": round((1 - opt_total / base_total) * 100, 2) if base_total else 0.0,
        "rows": rows,
    }
    if args.json_out:
        Path(args.json_out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("tasks", "baseline_chars", "optimized_chars", "reduction_pct")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
