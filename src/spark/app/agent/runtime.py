"""Port-driven agent runtime (W2 skeleton).

This is the application-layer turn coordinator.  It depends only on the
``domain`` value objects and the ``ports`` protocols, so it can run against
production adapters, in-memory fakes, or recorded golden events.  The legacy
``spark.core.loop.AgentLoop`` remains the default production path; this class
is the seam that W3 can migrate behind without changing external behaviour.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from spark.domain.events import Event
from spark.domain.models import ToolCallRef
from spark.ports.clock import Clock
from spark.ports.events import EventSink
from spark.ports.llm import LLMClient
from spark.ports.tool import ToolExecutor


@dataclass
class AgentRuntime:
    """Run one agent turn using injected ports.

    The runtime is deliberately storage-agnostic: a caller may load history and
    persist results through a ``SessionRepository`` adapter around it.  The
    event sequence is deterministic, which makes fake-port replay possible.
    """

    llm: LLMClient
    tools: ToolExecutor
    events: EventSink
    clock: Clock
    max_rounds: int = 8
    tools_schemas: Sequence[Mapping[str, Any]] = ()

    def __post_init__(self) -> None:
        self._seq = 0
        self._history: list[dict[str, Any]] = []

    def _emit(self, type_: str, data: Mapping[str, Any] | None = None) -> Event:
        self._seq += 1
        event = Event(type=type_, data=dict(data or {}), seq=self._seq)
        self.events.emit(event)
        return event

    async def run_turn(
        self,
        user_text: str,
        *,
        ctx: Any = None,
        images: Sequence[str] | None = None,
    ) -> list[Event]:
        """Execute a bounded tool-calling turn and return the emitted events."""
        out: list[Event] = []
        started = self.clock.now()
        out.append(
            self._emit(
                "turn_start",
                {"user_text": user_text, "images": list(images or [])},
            )
        )
        self._history.append({"role": "user", "content": user_text})
        messages = list(self._history)

        for _round in range(max(1, int(self.max_rounds))):
            calls: list[ToolCallRef] = []
            async for event in self.llm.stream(messages, self.tools_schemas):
                if event.type == "tool_call":
                    call = self._tool_call_from_event(event)
                    if call is None:
                        out.append(self._emit("tool_error", {"error": "invalid tool_call event"}))
                        continue
                    calls.append(call)
                    out.append(self._emit("tool_call", dict(event.data)))
                    result = self.tools.execute(call, ctx)
                    out.append(
                        self._emit(
                            "tool_result",
                            {
                                "call_id": result.call_id,
                                "name": call.name,
                                "ok": result.ok,
                                "content": result.content,
                                "error": result.error,
                                "data": dict(result.data),
                            },
                        )
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "tool_call_id": result.call_id,
                            "name": call.name,
                            "content": result.content,
                        }
                    )
                else:
                    copied = self._emit(event.type, dict(event.data))
                    out.append(copied)
            if not calls:
                break

        out.append(
            self._emit(
                "turn_end",
                {
                    "duration_ms": max(0.0, self.clock.now() - started) * 1000.0,
                },
            )
        )
        return out

    async def iter_turn(self, user_text: str, *, ctx: Any = None, images=None):
        """Async-iterator facade used by surfaces that stream events."""
        for event in await self.run_turn(user_text, ctx=ctx, images=images):
            yield event

    @staticmethod
    def _tool_call_from_event(event: Event) -> ToolCallRef | None:
        data = event.data
        raw = data.get("tool_call") if isinstance(data, Mapping) else None
        if isinstance(raw, Mapping):
            call_id = str(raw.get("id") or data.get("id") or "")
            name = str(raw.get("name") or data.get("name") or "")
            arguments = raw.get("arguments") or data.get("arguments") or {}
        else:
            call_id = str(data.get("id") or "")
            name = str(data.get("name") or "")
            arguments = data.get("arguments") or {}
        if not call_id or not name or not isinstance(arguments, Mapping):
            return None
        return ToolCallRef(id=call_id, name=name, arguments=dict(arguments))


__all__ = ["AgentRuntime"]
