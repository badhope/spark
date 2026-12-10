#!/usr/bin/env python3
"""Run the fixed inline-edit scenarios against a real provider.

This measures what can be measured without a human: replacement is code-like,
contains the expected fragment, and how long it takes. Acceptance rate still
needs a person; the script records `matched` only, never calls it acceptance.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import statistics
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCENARIOS = ROOT / "evals" / "inline" / "edit-scenarios.json"


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", (text or "").strip())


def _percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, int(round((pct / 100.0) * len(ordered))))
    return round(ordered[min(rank, len(ordered)) - 1], 1)


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="https://xingji.badhope.top/v1")
    parser.add_argument("--model", default="agnes-3.0-flash")
    parser.add_argument("--api-key-env", default="SPARK_BENCH_KEY")
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--warmup", type=int, default=1)
    parser.add_argument("--json-out", default="/tmp/inline-bench.json")
    args = parser.parse_args()

    key = os.environ.get(args.api_key_env, "")
    if not key:
        raise SystemExit(f"missing API key env: {args.api_key_env}")
    from spark.config import SparkConfig
    from spark.inline_edit import generate_inline_edit
    from spark.providers.factory import create_provider

    cfg = SparkConfig()
    cfg.provider.name = "openai_compat"
    cfg.provider.base_url = args.base_url
    cfg.provider.model = args.model
    cfg.provider.api_key = key
    cfg.provider.api_keys = []
    cfg.provider.fallback_models = []
    provider = create_provider(cfg)

    items = json.loads(SCENARIOS.read_text(encoding="utf-8"))["scenarios"]
    if args.limit:
        items = items[: args.limit]
    warmup_ms = 0.0
    for _ in range(max(0, args.warmup)):
        started = time.monotonic()
        try:
            await generate_inline_edit(provider, items[0])
        except Exception:  # noqa: BLE001 — warmup failure shows up in the measured rows
            pass
        warmup_ms = round((time.monotonic() - started) * 1000, 1)
    rows = []
    for item in items:
        started = time.monotonic()
        try:
            result = await generate_inline_edit(provider, item)
            text = str(result.get("text") or "")
            matched = any(_norm(exp) in _norm(text) for exp in item.get("expect", []))
            rows.append({
                "id": item["id"],
                "ok": bool(result.get("ok")),
                "matched": matched,
                "latency_ms": result.get("latency_ms") or round((time.monotonic() - started) * 1000, 1),
                "text": text[:800],
            })
        except Exception as exc:  # noqa: BLE001 — record provider failure, keep going
            rows.append({
                "id": item["id"], "ok": False, "matched": False,
                "latency_ms": round((time.monotonic() - started) * 1000, 1),
                "error": str(exc)[:300],
            })
        last = rows[-1]
        print(f"{last['id']}: match={last['matched']} {last['latency_ms']}ms")
        await asyncio.sleep(0.2)

    latencies = [r["latency_ms"] for r in rows if r.get("ok")]
    report = {
        "model": args.model,
        "base_url": args.base_url,
        "scenarios": len(rows),
        "ok": sum(1 for r in rows if r.get("ok")),
        "matched": sum(1 for r in rows if r.get("matched")),
        "match_rate": round(sum(1 for r in rows if r.get("matched")) / max(1, len(rows)), 4),
        "p50_ms": _percentile(latencies, 50),
        "p95_ms": _percentile(latencies, 95),
        "median_ms": round(statistics.median(latencies), 1) if latencies else 0.0,
        "warmup_ms": warmup_ms,
        "rows": rows,
    }
    Path(args.json_out).write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("scenarios", "ok", "matched", "match_rate", "p50_ms", "p95_ms")}, ensure_ascii=False))
    return 0 if report["ok"] == len(rows) else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
