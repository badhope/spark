"""In-memory queue application service."""

from __future__ import annotations

from dataclasses import dataclass

from spark.domain.errors import ConflictError, NotFoundError
from spark.domain.ids import new_id


@dataclass
class QueueItem:
    id: str
    prompt: str
    state: str = "queued"
    attempts: int = 0
    error: str = ""


class QueueService:
    """A bounded, deterministic queue used by app-layer use cases."""

    def __init__(self, *, max_attempts: int = 3) -> None:
        self.max_attempts = max(1, int(max_attempts))
        self._items: list[QueueItem] = []

    def enqueue(self, prompt: str) -> QueueItem:
        if not prompt.strip():
            raise ConflictError("empty prompt")
        item = QueueItem(id=new_id("q_"), prompt=prompt.strip())
        self._items.append(item)
        return item

    def claim_next(self) -> QueueItem | None:
        for item in self._items:
            if item.state == "queued":
                item.state = "running"
                item.attempts += 1
                return item
        return None

    def finish(self, item_id: str) -> QueueItem:
        return self._set_state(item_id, "done")

    def fail(self, item_id: str, error: str) -> QueueItem:
        item = self._get(item_id)
        item.error = error
        item.state = "queued" if item.attempts < self.max_attempts else "failed"
        return item

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for item in self._items:
            out[item.state] = out.get(item.state, 0) + 1
        return out

    def _get(self, item_id: str) -> QueueItem:
        for item in self._items:
            if item.id == item_id:
                return item
        raise NotFoundError(f"queue item not found: {item_id}")

    def _set_state(self, item_id: str, state: str) -> QueueItem:
        item = self._get(item_id)
        item.state = state
        return item


__all__ = ["QueueItem", "QueueService"]
