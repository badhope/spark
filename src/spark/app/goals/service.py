"""Goal checklist application service."""

from __future__ import annotations

from dataclasses import dataclass

from spark.domain.errors import ValidationError


@dataclass
class GoalItem:
    item: str
    done: bool = False
    evidence: str = ""


class GoalService:
    """Enforce the evidence gate on long-range goals."""

    def __init__(self) -> None:
        self._items: list[GoalItem] = []

    def replace(self, items: list[dict]) -> list[GoalItem]:
        parsed: list[GoalItem] = []
        for raw in items:
            name = str(raw.get("item") or "").strip()
            if not name:
                raise ValidationError("goal item requires a non-empty item name")
            done = bool(raw.get("done"))
            evidence = str(raw.get("evidence") or "").strip()
            if done and not evidence:
                raise ValidationError(f"done goal item lacks evidence: {name}")
            parsed.append(GoalItem(item=name, done=done, evidence=evidence))
        if not parsed:
            raise ValidationError("goal checklist must not be empty")
        self._items = parsed
        return list(self._items)

    def progress(self) -> dict[str, object]:
        total = len(self._items)
        done = sum(1 for i in self._items if i.done)
        return {
            "total": total,
            "done": done,
            "complete": total > 0 and done == total,
            "items": list(self._items),
        }


__all__ = ["GoalItem", "GoalService"]
