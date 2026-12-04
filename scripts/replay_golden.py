"""Replay the W2 golden agent turns through the fake port runtime.

Usage:
    PYTHONPATH=src python scripts/replay_golden.py --all
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from spark.app.agent import AgentRuntime
from spark.domain.events import Event
from spark.domain.models import ToolCallRef, ToolResult

GOLDEN = Path("tests/golden/agent_turns.json")


class _Clock:
    def __init__(self) -> None:
        self.t = 0.0

    def now(self) -> float:
        self.t += 0.25
        return self.t


class _Sink:
    def __init__(self) -> None:
        self.events: list[Event] = []

    def emit(self, event: Event) -> None:
        self.events.append(event)


class _LLM:
    def __init__(self, rounds: list[list[dict[str, Any]]]) -> None:
        self.rounds = list(rounds)

    async def stream(self, messages, tools, **opts):
        for raw in self.rounds.pop(0):
            yield Event(type=str(raw["type"]), data=dict(raw.get("data") or {}))


class _Tools:
    def execute(self, call: ToolCallRef, ctx: Any) -> ToolResult:
        return ToolResult(call_id=call.id, ok=True, content=f"{call.name}:ok")


async def replay(case: dict[str, Any]) -> list[str]:
    sink = _Sink()
    runtime = AgentRuntime(
        llm=_LLM(case["llm_rounds"]),
        tools=_Tools(),
        events=sink,
        clock=_Clock(),
    )
    out = await runtime.run_turn(case["user"])
    return [e.type for e in out]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--all", action="store_true", help="replay every golden case")
    args = parser.parse_args()
    cases = json.loads(GOLDEN.read_text())
    if not args.all:
        parser.error("pass --all")
    failed = 0
    for case in cases:
        got = asyncio.run(replay(case))
        ok = got == case["expected_types"]
        print(f"{'PASS' if ok else 'FAIL'} {case['name']}: {got}")
        if not ok:
            failed += 1
    print(f"\n{len(cases) - failed}/{len(cases)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
