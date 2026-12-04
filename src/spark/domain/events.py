"""Transport-neutral event value objects.

Adapters may serialize these into SSE/JSON; the domain never depends on a web
framework or a particular stream format.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping


@dataclass(frozen=True, slots=True)
class Event:
    """One immutable event emitted by an application service."""

    type: str
    data: Mapping[str, Any] = field(default_factory=dict)
    seq: int = 0

    def with_seq(self, seq: int) -> "Event":
        return Event(type=self.type, data=self.data, seq=int(seq))


__all__ = ["Event"]
