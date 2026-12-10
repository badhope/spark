"""Goal 自动续跑：把“再来一轮”变成有停止条件、有证据的后台循环。

设计取舍：

* 这一层不直接调模型，``kick`` 由宿主注入（Web/CLI 各自包一层），
  因此可以在没有真实模型的情况下，用确定性假轮次验证所有停止条件。
* 进度不看模型自述，只看 ``goals.checklist`` 的实际变化：done 数增加、
  证据字符串变化、清单条目增减。模型说“我做了很多”不算进展。
* 每次停止都写 ``stop_reason`` 与事件，跨重启仍能解释“为什么没继续”。
* 后台不自动开跑：``continue_goal(confirm=False)`` 只返回 ``needs_confirm``，
  Web 横幅点一次“继续”之后才按规则自动。
"""
from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable

logger = logging.getLogger(__name__)

DEFAULT_MAX_TURNS = 8
MAX_CONSECUTIVE_NO_PROGRESS = 2


@dataclass
class GoalTurn:
    """One injected turn's observable outcome."""

    text: str = ""
    failed: bool = False
    cost_usd: float = 0.0
    error: str = ""


@dataclass
class GoalRunResult:
    status: str
    reason: str = ""
    turns: int = 0
    cost_usd: float = 0.0
    last_text: str = ""
    events: list[dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "reason": self.reason,
            "turns": self.turns,
            "cost_usd": round(self.cost_usd, 6),
            "last_text": self.last_text[:1000],
            "events": self.events,
        }


def _fingerprint(goal: dict | None) -> tuple:
    if not goal:
        return ()
    checklist = goal.get("checklist") or []
    return (
        len(checklist),
        sum(1 for item in checklist if item.get("done")),
        tuple(str(item.get("evidence") or "") for item in checklist),
        str(goal.get("status") or ""),
    )


def _evidence(goal: dict | None) -> list[dict[str, str]]:
    if not goal:
        return []
    return [
        {"item": str(item.get("item") or ""), "evidence": str(item.get("evidence") or "")}
        for item in (goal.get("checklist") or [])
        if item.get("done") and str(item.get("evidence") or "").strip()
    ]


class GoalRunner:
    """Drive one active goal forward with hard stops.

    ``kick(goal, turn_index) -> GoalTurn`` must run exactly one agent turn and
    return its cost. Exceptions are treated as a failed turn, not swallowed.
    """

    def __init__(
        self,
        store: Any,
        kick: Callable[[dict, int], GoalTurn],
        *,
        max_turns: int = DEFAULT_MAX_TURNS,
        max_cost_usd: float = 0.0,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.store = store
        self.kick = kick
        self.max_turns = max(1, int(max_turns))
        self.max_cost_usd = max(0.0, float(max_cost_usd or 0.0))
        self.clock = clock
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def continue_goal(self, session_id: str, *, confirm: bool = False) -> GoalRunResult:
        goal = self.store.get_active_goal(session_id)
        if goal is None:
            return GoalRunResult(status="no_goal", reason="no active goal")
        if goal.get("stop_reason") and not confirm:
            return GoalRunResult(
                status="needs_confirm",
                reason=str(goal.get("stop_reason") or "stopped"),
                events=[{"type": "goal_needs_confirm", "reason": goal.get("stop_reason")}],
            )

        events: list[dict[str, Any]] = []
        turns = 0
        cost = 0.0
        no_progress = 0
        last_text = ""
        before = _fingerprint(goal)

        while turns < self.max_turns:
            if self._cancelled:
                return self._stop(goal, "cancelled", "user cancelled", turns, cost, last_text, events)
            turns += 1
            try:
                turn = self.kick(goal, turns)
            except Exception as exc:  # noqa: BLE001 - one bad turn must not hang the goal
                logger.warning("goal turn failed", exc_info=True)
                turn = GoalTurn(failed=True, error=f"{type(exc).__name__}: {exc}")
            cost += max(0.0, float(turn.cost_usd or 0.0))
            last_text = turn.text or last_text
            events.append(
                {
                    "type": "goal_turn",
                    "turn": turns,
                    "failed": bool(turn.failed),
                    "error": turn.error,
                    "cost_usd": round(cost, 6),
                }
            )

            goal = self.store.get_active_goal(session_id)
            if goal is None:
                latest = (self.store.list_goals(session_id) or [None])[0]
                closed = str((latest or {}).get("status") or "done")
                return self._stop(
                    latest,
                    closed if closed in ("done", "cancelled") else "done",
                    "goal closed",
                    turns,
                    cost,
                    last_text,
                    events,
                )

            after = _fingerprint(goal)
            progressed = after != before
            before = after
            no_progress = 0 if progressed else no_progress + 1

            self.store.update_goal_run(
                goal["id"],
                auto_turns=turns,
                last_run_at=self.clock(),
                stop_reason="",
                evidence=_evidence(goal),
            )

            if turn.failed:
                return self._stop(goal, "error", turn.error or "turn failed", turns, cost, last_text, events)
            if self.max_cost_usd and cost >= self.max_cost_usd:
                return self._stop(goal, "budget", f"cost {cost:.4f} >= {self.max_cost_usd:.4f}", turns, cost, last_text, events)
            if no_progress >= MAX_CONSECUTIVE_NO_PROGRESS:
                return self._stop(goal, "no_progress", "two turns without checklist progress", turns, cost, last_text, events)

        return self._stop(goal, "max_turns", f"reached {self.max_turns} turns", turns, cost, last_text, events)

    def _stop(
        self,
        goal: dict | None,
        status: str,
        reason: str,
        turns: int,
        cost: float,
        last_text: str,
        events: list[dict[str, Any]],
    ) -> GoalRunResult:
        if goal is not None:
            try:
                self.store.update_goal_run(
                    goal["id"],
                    auto_turns=turns,
                    last_run_at=self.clock(),
                    stop_reason=f"{status}: {reason}"[:240],
                    evidence=_evidence(goal),
                )
            except Exception:  # pragma: no cover - persistence must not mask a stop reason
                logger.debug("goal stop write failed", exc_info=True)
        events.append({"type": "goal_stopped", "status": status, "reason": reason, "turn": turns})
        return GoalRunResult(status=status, reason=reason, turns=turns, cost_usd=cost, last_text=last_text, events=events)
