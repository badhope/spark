"""Goal 续跑接口：GET 列出活跃/可续跑目标，POST 让用户点一次后后台自动跑。

边界：

* 同一会话同时只允许一个续跑线程；重复点击返回 ``already_running``。
* 续跑只推进已经存在的活跃目标，不会替用户新建目标。
* 线程内任何异常都写回 ``stop_reason``，不把错误留在日志里就算完。
"""
from __future__ import annotations

import threading
import time
from typing import Any

from spark.core.goal_runner import GoalRunner, GoalTurn
from spark.web._handlers_auth import auth_principal
from spark.web._httpbase import HandlerBase
from spark.web._routing import _route_state

_RUNNING: set[str] = set()
_RUNNING_LOCK = threading.Lock()


def _goal_payload(goal: dict | None) -> dict | None:
    if not goal:
        return None
    keys = (
        "id",
        "session_id",
        "objective",
        "status",
        "checklist",
        "note",
        "last_run_at",
        "stop_reason",
        "auto_turns",
    )
    return {key: goal.get(key) for key in keys}


def handle_goals_get(handler: HandlerBase) -> None:
    state = _route_state(handler)
    principal = auth_principal(handler) or {}
    owner = str(principal.get("owner_id") or "admin")
    resumable = [
        item
        for item in state.store.list_resumable_goals()
        if state.session_owned_by(str(item.get("session_id") or ""), owner)
    ]
    current = state.store.get_active_goal(state.session_id) if state.session_id else None
    handler._json(
        200,
        {
            "current": _goal_payload(current),
            "resumable": [_goal_payload(item) for item in resumable],
        },
    )


def _resume_prompt(goal: dict) -> str:
    lines = [
        "继续推进当前目标，不要重做已完成项。",
        f"目标：{goal.get('objective') or ''}",
        "当前清单：",
    ]
    for item in goal.get("checklist") or []:
        mark = "已完成" if item.get("done") else "未完成"
        evidence = f"；证据：{item['evidence']}" if item.get("evidence") else ""
        lines.append(f"- [{mark}] {item.get('item')}{evidence}")
    lines.append(
        "先做下一个未完成项；做完后用 goal_update 整表回报，done 的条目必须带可核查证据。"
    )
    return "\n".join(lines)


def _run_resume(state: Any, session_id: str, max_turns: int, max_cost_usd: float) -> None:
    runtime = state.runtime_for(session_id) or state.get_runtime(session_id)
    if runtime is None:
        _finish(state, session_id, "error: runtime unavailable")
        return

    budgets: dict[str, float] = {"start": _session_cost(state, session_id)}

    def kick(goal: dict, turn: int) -> GoalTurn:
        if not runtime.turn_lock.acquire(blocking=False):
            return GoalTurn(failed=True, error="agent busy: another turn is running")
        try:
            events = list(runtime.loop.iter_turn_sync(_resume_prompt(goal), timeout_sec=900))
        except Exception as exc:  # noqa: BLE001 - surfaced as a failed turn
            return GoalTurn(failed=True, error=f"{type(exc).__name__}: {exc}")
        finally:
            runtime.turn_lock.release()
        text = ""
        failed = False
        for event in events:
            kind = getattr(event, "type", "")
            if kind == "text_delta":
                text += getattr(event, "text", "") or ""
            elif kind == "turn_error":
                failed = True
                text = getattr(event, "text", "") or "turn failed"
        delta = max(0.0, _session_cost(state, session_id) - budgets["start"])
        budgets["start"] += delta
        return GoalTurn(text=text, failed=failed, cost_usd=delta)

    try:
        result = GoalRunner(
            state.store,
            kick,
            max_turns=max_turns,
            max_cost_usd=max_cost_usd,
        ).continue_goal(session_id, confirm=True)
        stop_reason = f"{result.status}: {result.reason}"[:240]
        if result.status == "done":
            stop_reason = ""
    except Exception as exc:  # noqa: BLE001 - must not leave a dead "running" flag
        stop_reason = f"error: {type(exc).__name__}: {exc}"[:240]
    _finish(state, session_id, stop_reason)


def _session_cost(state: Any, session_id: str) -> float:
    try:
        usage = state.store.session_token_usage(session_id, model=state.cfg.provider.model)
        return float(usage.get("cost_usd") or 0.0)
    except Exception:
        return 0.0


def _finish(state: Any, session_id: str, stop_reason: str) -> None:
    with _RUNNING_LOCK:
        _RUNNING.discard(session_id)
    if stop_reason:
        goal = state.store.get_active_goal(session_id)
        if goal is not None:
            state.store.update_goal_run(
                goal["id"],
                auto_turns=int(goal.get("auto_turns") or 0),
                last_run_at=time.time(),
                stop_reason=stop_reason,
                evidence=[
                    {"item": str(c.get("item") or ""), "evidence": str(c.get("evidence") or "")}
                    for c in (goal.get("checklist") or [])
                    if c.get("done") and c.get("evidence")
                ],
            )


def handle_goals_continue(handler: HandlerBase, body: dict) -> None:
    state = _route_state(handler)
    session_id = str(body.get("session_id") or state.session_id or "").strip()
    if not session_id:
        handler._json(400, {"error": "session_id required"})
        return
    principal = auth_principal(handler) or {}
    owner = str(principal.get("owner_id") or "admin")
    if state.store.get_session(session_id) is None or not state.session_owned_by(session_id, owner):
        handler._json(404, {"error": "unknown session"})
        return
    goal = state.store.get_active_goal(session_id)
    if goal is None:
        handler._json(409, {"error": "no active goal"})
        return
    with _RUNNING_LOCK:
        if session_id in _RUNNING:
            handler._json(409, {"error": "already_running"})
            return
        _RUNNING.add(session_id)
    try:
        max_turns = int(body.get("max_turns") or getattr(state.cfg.agent, "goal_auto_turns", 8) or 8)
        max_cost = float(body.get("max_cost_usd") or 0.0)
    except (TypeError, ValueError):
        max_turns, max_cost = 8, 0.0
    thread = threading.Thread(
        target=_run_resume,
        args=(state, session_id, max(1, min(max_turns, 20)), max(0.0, max_cost)),
        name=f"goal-resume-{session_id}",
        daemon=True,
    )
    thread.start()
    handler._json(202, {"started": True, "session_id": session_id, "max_turns": max_turns})
