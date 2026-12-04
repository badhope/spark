"""Review summary application service."""

from __future__ import annotations

from collections import Counter

from spark.domain.events import Event


class ReviewService:
    """Turn an event stream into a small review summary."""

    def summarize(self, events: list[Event]) -> dict[str, object]:
        counts = Counter(e.type for e in events)
        failures = [
            dict(e.data)
            for e in events
            if e.type in {"tool_error", "error"} or e.data.get("ok") is False
        ]
        return {
            "event_count": len(events),
            "event_types": dict(sorted(counts.items())),
            "failures": failures,
            "ok": not failures,
        }


__all__ = ["ReviewService"]
