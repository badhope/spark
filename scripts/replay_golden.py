"""Replay the W2 golden agent turns against a running Spark HTTP gateway.

The original in-process fake runtime (`spark.app.agent`) was retired when the
production control flow moved to `spark.core.graph`. What remains useful is the
W4 edge check: send the same prompts through a real gateway/SSE endpoint and
compare the event-type sequence.

Usage:
    PYTHONPATH=src python scripts/replay_golden.py --all --via http://127.0.0.1:8088
    PYTHONPATH=src python scripts/replay_golden.py --all --via https://host --token "$SPARK_TOKEN"
"""
from __future__ import annotations

import argparse
import json
import urllib.request
from pathlib import Path
from typing import Any

GOLDEN = Path("tests/golden/agent_turns.json")


def replay_http(base: str, token: str, case: dict[str, Any]) -> list[str]:
    request = urllib.request.Request(
        base.rstrip("/") + "/api/chat/stream",
        data=json.dumps({"prompt": case["user"]}).encode(),
        headers={"Content-Type": "application/json", "X-Spark-Token": token},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=60) as response:
        got: list[str] = []
        for raw in response:
            line = raw.decode("utf-8", "replace").strip()
            if not line.startswith("data:"):
                continue
            body = line[5:].strip()
            if not body or body == "[DONE]":
                continue
            event = json.loads(body)
            got.append(str(event.get("type") or ""))
        return got


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true", help="replay every golden case")
    parser.add_argument("--via", required=True, help="HTTP gateway base URL")
    parser.add_argument("--token", default="", help="X-Spark-Token for --via")
    args = parser.parse_args()
    cases = json.loads(GOLDEN.read_text())
    if not args.all:
        parser.error("pass --all")
    failed = 0
    for case in cases:
        got = replay_http(args.via, args.token, case)
        ok = got == case["expected_types"]
        print(f"{'PASS' if ok else 'FAIL'} {case['name']}: {got}")
        if not ok:
            failed += 1
    print(f"\n{len(cases) - failed}/{len(cases)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
