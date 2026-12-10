#!/usr/bin/env python3
"""Evaluate code-index recall against a frozen query set.

Usage:
  python scripts/eval_recall.py \
    --repo-root spark=. \
    --repo-root itsdangerous=/tmp/aut05-local/aut05-tasks/itsdangerous-01 \
    --repo-root click=/tmp/aut05-local/aut05-tasks/click-04 \
    --repo-root jsonlog=/tmp/aut05-local/aut05-tasks/jsonlog-05
"""
from __future__ import annotations

import argparse
import json
import tempfile
from pathlib import Path

from spark.semantic_index import CodeIndex


def _parse_repo(raw: str) -> tuple[str, Path]:
    if "=" not in raw:
        raise argparse.ArgumentTypeError("use NAME=PATH")
    name, path = raw.split("=", 1)
    return name, Path(path).expanduser().resolve()


def _hit_matches(hit_path: str, expected: str) -> bool:
    return Path(hit_path).as_posix().endswith("/" + expected) or Path(hit_path).as_posix() == expected


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--queries", default="evals/context/queries.jsonl")
    parser.add_argument("--repo-root", action="append", type=_parse_repo, default=[])
    parser.add_argument("--top-k", type=int, default=10)
    parser.add_argument("--rebuild", action="store_true")
    parser.add_argument("--json-out", type=Path)
    args = parser.parse_args()

    roots = dict(args.repo_root)
    if not roots:
        # Defaults for local reproduction; missing paths are reported, not guessed.
        roots = {
            "spark": Path(".").resolve(),
            "itsdangerous": Path("/tmp/aut05-local/aut05-tasks/itsdangerous-01"),
            "click": Path("/tmp/aut05-local/aut05-tasks/click-04"),
            "jsonlog": Path("/tmp/aut05-local/aut05-tasks/jsonlog-05"),
        }
    queries = [json.loads(line) for line in Path(args.queries).read_text(encoding="utf-8").splitlines() if line.strip()]
    missing = sorted({q["repo"] for q in queries if q["repo"] not in roots})
    if missing:
        print("missing repo roots:", ", ".join(missing), file=__import__("sys").stderr)
        return 2

    rows = []
    for repo, root in roots.items():
        group = [q for q in queries if q["repo"] == repo]
        if not group:
            continue
        if not root.exists():
            print(f"repo root not found: {repo}={root}", file=__import__("sys").stderr)
            return 2
        home = Path(tempfile.mkdtemp(prefix=f"spark-recall-{repo}-"))
        index = CodeIndex(root, home)
        status = index.refresh(force=args.rebuild)
        print(f"index {repo}: files={status.files} chunks={status.chunks}", file=__import__("sys").stderr)
        for q in group:
            hits = index.search(q["query"], top_k=args.top_k)
            rank = None
            for i, hit in enumerate(hits, 1):
                if any(_hit_matches(hit["path"], expected) for expected in q["expected_paths"]):
                    rank = i
                    break
            rows.append({
                "id": q["id"], "repo": repo, "query": q["query"],
                "expected_paths": q["expected_paths"], "rank": rank,
                "hits": [{"path": h["path"], "start_line": h["start_line"], "score": h["score"]} for h in hits],
            })

    metrics = {}
    for k in (1, 5, 10):
        hit = sum(1 for r in rows if r["rank"] is not None and r["rank"] <= k)
        metrics[f"recall@{k}"] = round(hit / len(rows), 4) if rows else 0.0
    metrics["mrr"] = round(sum(1.0 / r["rank"] for r in rows if r["rank"]) / len(rows), 4) if rows else 0.0
    metrics["queries"] = len(rows)
    per_repo = {}
    for repo in sorted({r["repo"] for r in rows}):
        rs = [r for r in rows if r["repo"] == repo]
        per_repo[repo] = {
            "queries": len(rs),
            "recall@10": round(sum(1 for r in rs if r["rank"] is not None and r["rank"] <= 10) / len(rs), 4),
        }
    payload = {"metrics": metrics, "per_repo": per_repo, "rows": rows}
    if args.json_out:
        args.json_out.parent.mkdir(parents=True, exist_ok=True)
        args.json_out.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"metrics": metrics, "per_repo": per_repo}, ensure_ascii=False, indent=2))
    return 0 if metrics["recall@10"] >= 0.8 else 1


if __name__ == "__main__":
    raise SystemExit(main())
