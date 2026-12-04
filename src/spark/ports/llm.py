"""Port: streaming language model client."""

from __future__ import annotations

from typing import Any, AsyncIterator, Mapping, Protocol, Sequence, runtime_checkable

from spark.domain.events import Event


@runtime_checkable
class LLMClient(Protocol):
    """Stream a model turn as domain events.

    Implementations own provider/protocol details; callers only see events.
    """

    def stream(
        self,
        messages: Sequence[Mapping[str, Any]],
        tools: Sequence[Mapping[str, Any]],
        **opts: Any,
    ) -> AsyncIterator[Event]: ...


__all__ = ["LLMClient"]
