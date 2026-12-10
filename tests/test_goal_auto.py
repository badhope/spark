"""Goal 自动续跑：10 个固定用例，覆盖“该继续/该停/该问人”。"""
from __future__ import annotations

from pathlib import Path

from spark.core.goal_runner import GoalRunner, GoalTurn
from spark.store import SessionStore


class FakeStore:
    """Minimal goals surface; the real store is exercised separately below."""

    def __init__(self, goal: dict | None) -> None:
        self.goal = goal
        self.history: list[dict] = []
        self.run_updates: list[dict] = []

    def get_active_goal(self, session_id: str) -> dict | None:
        if self.goal and self.goal.get("status") == "active":
            return self.goal
        return None

    def list_goals(self, session_id: str, active_only: bool = False) -> list[dict]:
        return [self.goal] if self.goal else []

    def update_goal_run(self, goal_id: str, **kwargs) -> None:
        self.run_updates.append(kwargs)
        if self.goal:
            self.goal["stop_reason"] = kwargs.get("stop_reason", "")

    def close(self, status: str) -> None:
        if self.goal:
            self.goal["status"] = status


def _goal(items: int = 2) -> dict:
    return {
        "id": "g1",
        "session_id": "s1",
        "objective": "让测试全绿",
        "status": "active",
        "checklist": [
            {"item": f"step {i}", "done": False, "evidence": ""} for i in range(items)
        ],
        "stop_reason": "",
    }


def _progress_kick(store: FakeStore, complete_on: int):
    def kick(goal: dict, turn: int) -> GoalTurn:
        done = sum(1 for item in goal["checklist"] if item["done"])
        if done < len(goal["checklist"]):
            goal["checklist"][done]["done"] = True
            goal["checklist"][done]["evidence"] = f"pytest -q (turn {turn})"
        if turn >= complete_on and all(i["done"] for i in goal["checklist"]):
            store.close("done")
        return GoalTurn(text=f"turn {turn} ok", cost_usd=0.01)

    return kick


def test_auto_continues_until_done() -> None:
    store = FakeStore(_goal(2))
    result = GoalRunner(store, _progress_kick(store, 2)).continue_goal("s1")
    assert result.status == "done"
    assert result.turns == 2


def test_completes_on_first_turn() -> None:
    store = FakeStore(_goal(1))
    result = GoalRunner(store, _progress_kick(store, 1)).continue_goal("s1")
    assert result.status == "done"
    assert result.turns == 1


def test_user_cancel_is_respected() -> None:
    store = FakeStore(_goal(2))

    def kick(goal: dict, turn: int) -> GoalTurn:
        store.close("cancelled")
        return GoalTurn(text="cancelled by user")

    result = GoalRunner(store, kick).continue_goal("s1")
    assert result.status == "cancelled"
    assert "goal_stopped" in [e["type"] for e in result.events]


def test_failed_turn_stops_with_error() -> None:
    store = FakeStore(_goal(2))
    result = GoalRunner(store, lambda goal, turn: GoalTurn(failed=True, error="model 500")).continue_goal("s1")
    assert result.status == "error"
    assert "model 500" in result.reason


def test_needs_confirm_after_previous_stop() -> None:
    store = FakeStore({**_goal(2), "stop_reason": "max_turns: reached 8 turns"})
    called = {"n": 0}

    def kick(goal: dict, turn: int) -> GoalTurn:
        called["n"] += 1
        return GoalTurn()

    result = GoalRunner(store, kick).continue_goal("s1")
    assert result.status == "needs_confirm"
    assert called["n"] == 0, "background must not start without the user's click"


def test_no_progress_stops_after_two_turns() -> None:
    store = FakeStore(_goal(2))
    result = GoalRunner(store, lambda goal, turn: GoalTurn(text="thinking...")).continue_goal("s1")
    assert result.status == "no_progress"
    assert result.turns == 2


def test_progress_resets_no_progress_counter() -> None:
    store = FakeStore(_goal(3))
    state = {"done": 0, "turn": 0}

    def kick(goal: dict, turn: int) -> GoalTurn:
        state["turn"] += 1
        # turn1 progress, turn2 nothing, turn3 progress, turn4 nothing, turn5 nothing → stop
        if turn in (1, 3):
            goal["checklist"][state["done"]]["done"] = True
            goal["checklist"][state["done"]]["evidence"] = f"evidence {turn}"
            state["done"] += 1
        return GoalTurn(text="ok")

    result = GoalRunner(store, kick, max_turns=10).continue_goal("s1")
    assert result.status == "no_progress"
    assert result.turns == 5


def test_budget_stops() -> None:
    store = FakeStore(_goal(5))

    def kick(goal: dict, turn: int) -> GoalTurn:
        goal["checklist"][turn - 1]["done"] = True
        goal["checklist"][turn - 1]["evidence"] = f"evidence {turn}"
        return GoalTurn(cost_usd=0.03)

    result = GoalRunner(store, kick, max_cost_usd=0.05).continue_goal("s1")
    assert result.status == "budget"


def test_max_turns_stops_even_with_progress() -> None:
    store = FakeStore(_goal(10))

    def kick(goal: dict, turn: int) -> GoalTurn:
        goal["checklist"][turn - 1]["done"] = True
        goal["checklist"][turn - 1]["evidence"] = f"evidence {turn}"
        return GoalTurn(cost_usd=0.001)

    result = GoalRunner(store, kick, max_turns=3).continue_goal("s1")
    assert result.status == "max_turns"
    assert result.turns == 3


def test_stop_reason_and_evidence_persist_in_real_store(tmp_path: Path) -> None:
    store = SessionStore(tmp_path / "s.db")
    sid = store.create_session(tmp_path, "m")
    goal = store.upsert_goal(
        {
            "id": "g-real",
            "session_id": sid,
            "objective": "修完两个测试",
            "status": "active",
            "checklist": [{"item": "a", "done": True, "evidence": "pytest -q: 12 passed"}],
        }
    )
    store.update_goal_run(
        goal["id"], auto_turns=2, last_run_at=1.0, stop_reason="budget: spent $0.2", evidence=[{"item": "a", "evidence": "12 passed"}]
    )
    resumable = store.list_resumable_goals()
    assert resumable and resumable[0]["id"] == "g-real"
    assert resumable[0]["stop_reason"].startswith("budget")
    assert resumable[0]["evidence"][0]["evidence"] == "12 passed"
