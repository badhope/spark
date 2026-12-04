"""Contract tests for the W2 domain/ports skeleton.

The skeleton must be behavior-free: it only freezes small interfaces and keeps
the domain independent from every outer layer.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Any, AsyncIterator, Mapping

from spark.domain import Event, SessionRef, ToolCallRef, ToolResult, new_id
from spark.ports import Clock, EventSink, LLMClient, SessionRepository, ToolExecutor


def test_domain_has_no_spark_imports() -> None:
    root = Path(__file__).resolve().parents[1] / "src" / "spark" / "domain"
    offenders: list[str] = []
    for path in root.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
                offenders.extend(f"{path.name}: {name}" for name in names if name == "spark" or name.startswith("spark."))
            elif isinstance(node, ast.ImportFrom) and node.module:
                if node.module == "spark" or node.module.startswith("spark."):
                    offenders.append(f"{path.name}: {node.module}")
    assert not offenders, offenders


def test_domain_value_objects_are_small_and_opaque() -> None:
    event = Event(type="turn.delta", data={"text": "hi"})
    assert event.with_seq(3).seq == 3
    assert event.data == {"text": "hi"}
    assert new_id("s_") != new_id("s_")
    assert SessionRef(id="s1").owner_id == "admin"
    assert ToolCallRef(id="c1", name="list_dir").arguments == {}
    assert ToolResult(call_id="c1", ok=True, content="ok").ok


class _FakeLLM:
    async def stream(
        self,
        messages: list[Mapping[str, Any]],
        tools: list[Mapping[str, Any]],
        **opts: Any,
    ) -> AsyncIterator[Event]:
        yield Event(type="test.delta", data={"n": len(messages)})


class _FakeExecutor:
    def execute(self, call: ToolCallRef, ctx: Any) -> ToolResult:
        return ToolResult(call_id=call.id, ok=True, content=str(ctx))


class _FakeSessions:
    def __init__(self) -> None:
        self.rows: dict[str, SessionRef] = {}

    def get(self, session_id: str) -> SessionRef | None:
        return self.rows.get(session_id)

    def save(self, session: SessionRef) -> SessionRef:
        self.rows[session.id] = session
        return session

    def list(self, owner_id: str | None = None) -> list[SessionRef]:
        rows = list(self.rows.values())
        return [r for r in rows if owner_id is None or r.owner_id == owner_id]


class _FakeSink:
    def __init__(self) -> None:
        self.events: list[Event] = []

    def emit(self, event: Event) -> None:
        self.events.append(event)


class _FakeClock:
    def now(self) -> float:
        return 123.0


def test_ports_are_structural_and_fakes_satisfy_them() -> None:
    assert isinstance(_FakeLLM(), LLMClient)
    assert isinstance(_FakeExecutor(), ToolExecutor)
    assert isinstance(_FakeSessions(), SessionRepository)
    assert isinstance(_FakeSink(), EventSink)
    assert isinstance(_FakeClock(), Clock)


def test_fake_session_repository_keeps_owner_boundary() -> None:
    repo = _FakeSessions()
    repo.save(SessionRef(id="a", owner_id="admin"))
    repo.save(SessionRef(id="m", owner_id="user:2"))
    assert repo.get("m") is not None
    assert [row.id for row in repo.list("user:2")] == ["m"]
    assert [row.id for row in repo.list("admin")] == ["a"]


def test_event_sink_receives_events() -> None:
    sink = _FakeSink()
    sink.emit(Event(type="turn.start"))
    sink.emit(Event(type="turn.end", data={"ok": True}, seq=1))
    assert [event.type for event in sink.events] == ["turn.start", "turn.end"]
