from pathlib import Path
from types import SimpleNamespace

import spark.audit as audit
from spark.core.tool_runner import ToolRunnerMixin
from spark.models import ChatMessage, ToolCall
from spark.store import SessionStore
from spark.web._handlers_sessions import _handle_sessions_approval, _tool_entry


def _handler(state):
    handler = SimpleNamespace(
        _is_loopback=lambda: True,
        server=SimpleNamespace(state=state),
        _json=lambda status, payload: handler.responses.append((status, payload)),
        responses=[],
    )
    return handler


def test_session_approval_mode_is_persisted_and_reset(tmp_path: Path) -> None:
    store = SessionStore(tmp_path / "approval-mode.db")
    sid = store.create_session(tmp_path, "mock", title="mode")
    assert store.get_session(sid)["approval_mode"] == ""
    store.set_session_approval_mode(sid, "suggest")
    assert store.get_session(sid)["approval_mode"] == "suggest"
    store.set_session_approval_mode(sid, "")
    assert store.get_session(sid)["approval_mode"] == ""


def test_approval_mode_endpoint_sets_session_override_and_approver(tmp_path: Path) -> None:
    store = SessionStore(tmp_path / "approval-endpoint.db")
    sid = store.create_session(tmp_path, "mock", title="mode")
    runtime = SimpleNamespace(approval_mode="", approver=None, loop=None)
    loop = SimpleNamespace(
        _approval_override=None,
        approver=None,
        _apply_approval_profile=lambda _cfg: None,
    )
    runtime.loop = loop
    cfg = SimpleNamespace(agent=SimpleNamespace(approval="full-auto"))
    state = SimpleNamespace(
        store=store,
        cfg=cfg,
        runtime_for_account=lambda owner, session_id: runtime,
        session_owned_by=lambda session_id, owner: session_id == sid,
        _effective_approval=lambda target: str(target._approval_override or cfg.agent.approval),
    )
    handler = _handler(state)

    _handle_sessions_approval(handler, {"session_id": sid, "mode": "suggest"})
    status, payload = handler.responses[-1]
    assert status == 200
    assert payload["approval"] == "suggest"
    assert store.get_session(sid)["approval_mode"] == "suggest"
    assert runtime.approval_mode == "suggest"
    assert loop._approval_override == "suggest"
    assert loop.approver is runtime.approver and runtime.approver is not None

    # Switching to full-auto removes the rendezvous for this runtime only.
    _handle_sessions_approval(handler, {"session_id": sid, "mode": "full-auto"})
    status, payload = handler.responses[-1]
    assert status == 200 and payload["approval"] == "full-auto"
    assert runtime.approver is None and loop.approver is None

    # Invalid modes never reach the session or the loop.
    _handle_sessions_approval(handler, {"session_id": sid, "mode": "rm -rf"})
    status, payload = handler.responses[-1]
    assert status == 400


def test_tool_history_keeps_denied_outcome() -> None:
    message = ChatMessage(
        role="tool",
        name="shell",
        tool_call_id="call-1",
        content='{"error":"denied by user: list the plan first"}',
        tool_ok=False,
        tool_approval="deny",
    )
    entry = _tool_entry(message, 7)
    assert entry["ok"] is False
    assert entry["approval"] == "deny"
    assert entry["id"] == 7


def test_deny_reason_reaches_tool_error(monkeypatch) -> None:
    calls: list[tuple] = []
    monkeypatch.setattr(audit, "record", lambda *args, **kwargs: calls.append((args, kwargs)))
    runner = SimpleNamespace(session_id="s1")
    result = ToolRunnerMixin._refusal_result(
        runner,
        ToolCall(id="call-1", name="shell", arguments={"command": "rm -rf tmp"}),
        {"action": "deny", "reason": "先列方案，不要删除"},
    )
    assert result.ok is False
    assert result.payload["error"] == "denied by user: 先列方案，不要删除"
    assert calls and calls[0][1]["reason"] == "先列方案，不要删除"
