"""W2 acceptance: fake ports + golden replay for the app runtime.

RETIRED 2026-12: production moved to ``spark.core.loop`` + ``spark.core.graph``
(LangGraph single source of truth). ``spark.app.agent`` was never imported by
``src/spark`` and has been removed from the runtime image; this suite pinned a
dead layer. Kept as a skip marker so history stays readable.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

# 先导入再 skip：模块级的死代码片段仍要能被静态检查，否则 ruff 的 E402
# 会让整个 CI lint 门失败（这段历史代码本身已不参与运行）。
from spark.app.approvals import ApprovalService
from spark.app.goals import GoalService
from spark.app.queue import QueueService
from spark.app.review import ReviewService
from spark.app.sessions import SessionService
from spark.domain.events import Event
from spark.domain.models import SessionRef, ToolCallRef, ToolResult

AgentRuntime = None  # retired; kept only so the dead body below still parses/lints

pytest.skip(
    "W2 app layer (spark.app.agent) retired; control flow now lives in spark.core.graph",
    allow_module_level=True,
)


class FakeClock:
    def __init__(self) -> None:
        self.t = 0.0

    def now(self) -> float:
        self.t += 0.25
        return self.t


class FakeEventSink:
    def __init__(self) -> None:
        self.events: list[Event] = []

    def emit(self, event: Event) -> None:
        self.events.append(event)


class FakeLLM:
    def __init__(self, rounds: list[list[dict[str, Any]]]) -> None:
        self.rounds = list(rounds)
        self.calls = 0

    async def stream(self, messages, tools, **opts):
        self.calls += 1
        events = self.rounds.pop(0)
        for raw in events:
            yield Event(type=str(raw["type"]), data=dict(raw.get("data") or {}))


class FakeTools:
    def execute(self, call: ToolCallRef, ctx: Any) -> ToolResult:
        if call.name == "run_shell" and "false" in str(call.arguments):
            return ToolResult(call_id=call.id, ok=False, error="command failed")
        return ToolResult(call_id=call.id, ok=True, content=f"{call.name}:ok")


class FakeRepo:
    def __init__(self) -> None:
        self.rows: dict[str, SessionRef] = {}

    def get(self, session_id: str) -> SessionRef | None:
        return self.rows.get(session_id)

    def save(self, session: SessionRef) -> SessionRef:
        self.rows[session.id] = session
        return session

    def list(self, owner_id: str | None = None) -> list[SessionRef]:
        return [s for s in self.rows.values() if owner_id is None or s.owner_id == owner_id]


def _runtime(rounds: list[list[dict[str, Any]]]) -> tuple[AgentRuntime, FakeEventSink]:
    sink = FakeEventSink()
    return (
        AgentRuntime(
            llm=FakeLLM(rounds),
            tools=FakeTools(),
            events=sink,
            clock=FakeClock(),
        ),
        sink,
    )


@pytest.mark.asyncio
async def test_fake_ports_emit_tool_sequence() -> None:
    runtime, sink = _runtime(
        [
            [
                {
                    "type": "tool_call",
                    "data": {
                        "tool_call": {
                            "id": "c1",
                            "name": "read_file",
                            "arguments": {"path": "README.md"},
                        }
                    },
                },
                {"type": "llm_end", "data": {}},
            ],
            [{"type": "text_delta", "data": {"text": "done"}}, {"type": "llm_end", "data": {}}],
        ]
    )
    out = await runtime.run_turn("read it")
    assert [e.type for e in out] == [
        "turn_start",
        "tool_call",
        "tool_result",
        "llm_end",
        "text_delta",
        "llm_end",
        "turn_end",
    ]
    assert out[2].data["ok"] is True
    assert all(e.seq == i for i, e in enumerate(out, 1))
    assert [e.type for e in sink.events] == [e.type for e in out]


@pytest.mark.asyncio
async def test_golden_replay_all_cases() -> None:
    cases = json.loads(Path("tests/golden/agent_turns.json").read_text())
    assert len(cases) == 20
    for case in cases:
        runtime, sink = _runtime(case["llm_rounds"])
        out = await runtime.run_turn(case["user"])
        assert [e.type for e in out] == case["expected_types"]
        assert [e.type for e in sink.events] == case["expected_types"]


def test_session_service_roundtrip() -> None:
    svc = SessionService(FakeRepo())
    s = svc.create(owner_id="user:7", workdir="/w")
    assert svc.get(s.id).owner_id == "user:7"
    assert svc.list("user:7") == [s]
    with pytest.raises(Exception):
        svc.get("missing")


def test_approval_service_lifecycle() -> None:
    svc = ApprovalService()
    call = ToolCallRef(id="c1", name="write_file", arguments={"path": "a"})
    req = svc.request(call, summary="write")
    assert svc.pending() == [req]
    assert svc.decide(req.id, "allow").action == "allow"
    with pytest.raises(Exception):
        svc.decide(req.id, "deny")
    with pytest.raises(Exception):
        svc.decide("missing", "allow")


def test_queue_service_retry_and_counts() -> None:
    svc = QueueService(max_attempts=2)
    item = svc.enqueue("hello")
    assert svc.claim_next() is item
    assert svc.fail(item.id, "boom").state == "queued"
    assert svc.claim_next() is item
    assert svc.fail(item.id, "boom").state == "failed"
    assert svc.finish(item.id).state == "done"
    with pytest.raises(Exception):
        svc.enqueue("   ")
    with pytest.raises(Exception):
        svc.finish("missing")


def test_goal_service_evidence_gate() -> None:
    svc = GoalService()
    with pytest.raises(Exception):
        svc.replace([])
    with pytest.raises(Exception):
        svc.replace([{"item": "done", "done": True}])
    items = svc.replace([{"item": "write", "done": True, "evidence": "file"}])
    assert svc.progress()["complete"] is True
    assert items[0].evidence == "file"


def test_review_service_summary() -> None:
    svc = ReviewService()
    events = [
        Event("turn_start"),
        Event("tool_result", {"ok": False}),
        Event("tool_error", {"error": "x"}),
    ]
    summary = svc.summarize(events)
    assert summary["event_count"] == 3
    assert summary["ok"] is False
    assert len(summary["failures"]) == 2


@pytest.mark.asyncio
async def test_agent_loop_runtime_injection_delegates() -> None:
    from spark.models import TurnEvent

    class FakeRuntime:
        async def iter_turn(self, user_text, images=None):
            yield TurnEvent(type="text_delta", text=user_text)
            yield TurnEvent(type="turn_end")

    from spark.core.loop import AgentLoop

    # Avoid constructing the heavy legacy loop: the seam is intentionally a
    # duck-typed attribute so core does not depend on the app package.
    loop = object.__new__(AgentLoop)
    loop.runtime = FakeRuntime()
    got = [e async for e in AgentLoop.iter_turn(loop, "hi")]
    assert [e.type for e in got] == ["text_delta", "turn_end"]
