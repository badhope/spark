"""`/api/hooks`：用户钩子的列表、单条增删改与静态干跑。

运行时仍由 :class:`spark.hooks.HookRegistry` + :class:`spark.hooks.ShellHook`
负责；这里只做配置面的读写，不执行任何命令。写操作沿用现有设置事务：
agent 忙返回 ``409``，内存与落盘任何一步失败都回滚到旧配置和旧 AgentLoop。
"""

from __future__ import annotations

from typing import Any

from spark.config import HookConfig
from spark.errors import SparkError
from spark.hooks import (
    NOTIFY_ONLY_EVENTS,
    HookRegistry,
    _has_shell_metacharacters,
)
from spark.web._handlers_common import _save_config, audit_event
from spark.web._handlers_settings import _parse_hooks
from spark.web._httpbase import HandlerBase
from spark.web._routing import _route_state

_ALLOWED_HOOK_FIELDS = frozenset(
    {"event", "command", "args", "name", "timeout_sec", "on_deny"}
)


def _hook_id(index: int) -> str:
    return f"hook-{index}"


def _hook_issues(hook: HookConfig) -> list[str]:
    """Reasons the runtime would silently skip this hook."""
    issues: list[str] = []
    if hook.event not in HookRegistry.EVENTS:
        issues.append(f"unknown event: {hook.event}")
    if not hook.command.strip():
        issues.append("command is required")
    if _has_shell_metacharacters(hook.command):
        issues.append("command contains shell metacharacters")
    for index, value in enumerate(hook.args):
        if _has_shell_metacharacters(value):
            issues.append(f"args[{index}] contains shell metacharacters")
            break
    return issues


def _hook_payload(hook: HookConfig, index: int) -> dict[str, Any]:
    issues = _hook_issues(hook)
    return {
        "id": _hook_id(index),
        "index": index,
        "event": hook.event,
        "command": hook.command,
        "args": list(hook.args),
        "name": hook.name,
        "timeout_sec": hook.timeout_sec,
        "on_deny": hook.on_deny,
        "notify_only": hook.event in NOTIFY_ONLY_EVENTS,
        "runnable": not issues,
        "issues": issues,
    }


def _hooks_data(state: Any) -> dict[str, Any]:
    return {
        "items": [_hook_payload(hook, index) for index, hook in enumerate(state.cfg.hooks)],
        "events": list(HookRegistry.EVENTS),
        "notify_only": sorted(NOTIFY_ONLY_EVENTS),
    }


def _fail(handler: HandlerBase, status: int, code: str, message: str) -> None:
    handler._json(status, {"ok": False, "error": {"code": code, "message": message}})


def _parse_hook(
    raw: Any, existing: list[HookConfig]
) -> tuple[HookConfig | None, str | None]:
    parsed, error = _parse_hooks([raw], existing)
    if error or not parsed:
        return None, error or "invalid hook"
    hook = parsed[0]
    issues = _hook_issues(hook)
    if issues:
        return None, "; ".join(issues)
    return hook, None


def _resolve_index(state: Any, raw_id: Any) -> tuple[int | None, str | None]:
    value = str(raw_id or "").strip()
    if not value.startswith("hook-"):
        return None, "id must look like hook-0"
    suffix = value[len("hook-") :]
    if not suffix.isdigit():
        return None, "id must look like hook-0"
    index = int(suffix)
    if index >= len(state.cfg.hooks):
        return None, f"hook not found: {value}"
    return index, None


def _commit_hooks(state: Any, new_hooks: list[HookConfig]) -> None:
    """Apply hooks, rebuild the live loop, persist; rollback on any failure."""
    old_cfg = state.cfg.model_copy(deep=True)
    old_loop = state.loop
    try:
        state.cfg.hooks = new_hooks
        # ``rebuild_loop`` rebuilds from cfg *and* cfg.plugins.enabled, so plugin
        # hooks are re-registered instead of being replaced by config hooks only.
        state.rebuild_loop(session_id=state.session_id)
        _save_config(state.cfg)
    except Exception:
        for name in type(state.cfg).model_fields:
            setattr(state.cfg, name, getattr(old_cfg, name))
        state.loop = old_loop
        raise


def _mutation_response(
    handler: HandlerBase, state: Any, action: str, changed_id: str, event: str
) -> None:
    audit_event(
        "hooks_changed",
        action=action,
        hook_id=changed_id,
        event=event,
        count=len(state.cfg.hooks),
    )
    handler._json(200, {"ok": True, "data": _hooks_data(state)})


def handle_hooks_get(handler: HandlerBase) -> None:
    state = _route_state(handler)
    if state is None:
        _fail(handler, 503, "state_unavailable", "web state is not ready")
        return
    handler._json(200, _hooks_data(state))


def _test_result(hook: HookConfig, hook_id: str) -> dict[str, Any]:
    issues = _hook_issues(hook)
    payload = _hook_payload(hook, 0)
    payload["id"] = hook_id
    payload.pop("index", None)
    return {
        "id": hook_id,
        "hook": payload,
        "valid": not issues,
        "runnable": not issues,
        "notify_only": hook.event in NOTIFY_ONLY_EVENTS,
        "blocking": hook.event not in NOTIFY_ONLY_EVENTS,
        "argv": [hook.command, *hook.args],
        "executed": False,
        "would_run": not issues,
        "issues": issues,
    }


def _test_hook(handler: HandlerBase, state: Any, body: dict[str, Any]) -> None:
    draft = body.get("hook")
    if draft is not None:
        if not isinstance(draft, dict):
            _fail(handler, 400, "invalid_hook", "hook must be an object")
            return
        parsed, error = _parse_hooks([draft], state.cfg.hooks)
        if error or not parsed:
            _fail(handler, 400, "invalid_hook", error or "invalid hook")
            return
        hook = parsed[0]
        handler._json(200, {"ok": True, "data": _test_result(hook, "draft")})
        return
    index, error = _resolve_index(state, body.get("id"))
    if error or index is None:
        _fail(handler, 404, "hook_not_found", error or "hook not found")
        return
    hook = state.cfg.hooks[index]
    handler._json(
        200, {"ok": True, "data": _test_result(hook, _hook_id(index))}
    )


def _create_hook(handler: HandlerBase, state: Any, body: dict[str, Any]) -> None:
    raw = body.get("hook")
    if not isinstance(raw, dict):
        _fail(handler, 400, "invalid_hook", "hook must be an object")
        return
    hook, error = _parse_hook(raw, state.cfg.hooks)
    if error or hook is None:
        _fail(handler, 400, "invalid_hook", error or "invalid hook")
        return
    new_hooks = [*state.cfg.hooks, hook]
    try:
        _commit_hooks(state, new_hooks)
    except SparkError as exc:
        _fail(handler, 400, "hooks_rejected", str(exc))
        return
    except Exception:
        _fail(handler, 500, "save_failed", "hooks update failed")
        return
    _mutation_response(handler, state, "create", _hook_id(len(new_hooks) - 1), hook.event)


def _update_hook(handler: HandlerBase, state: Any, body: dict[str, Any]) -> None:
    index, id_error = _resolve_index(state, body.get("id"))
    if id_error or index is None:
        _fail(handler, 404, "hook_not_found", id_error or "hook not found")
        return
    raw = body.get("hook")
    if not isinstance(raw, dict):
        _fail(handler, 400, "invalid_hook", "hook must be an object")
        return
    old = state.cfg.hooks[index]
    merged = old.model_dump()
    merged.update(
        {key: raw[key] for key in _ALLOWED_HOOK_FIELDS if key in raw}
    )
    hook, error = _parse_hook(merged, state.cfg.hooks)
    if error or hook is None:
        _fail(handler, 400, "invalid_hook", error or "invalid hook")
        return
    if hook == old:
        # An unchanged PATCH must not rebuild the AgentLoop or rewrite config.
        handler._json(200, {"ok": True, "data": _hooks_data(state)})
        return
    new_hooks = list(state.cfg.hooks)
    new_hooks[index] = hook
    try:
        _commit_hooks(state, new_hooks)
    except SparkError as exc:
        _fail(handler, 400, "hooks_rejected", str(exc))
        return
    except Exception:
        _fail(handler, 500, "save_failed", "hooks update failed")
        return
    _mutation_response(handler, state, "update", _hook_id(index), hook.event)


def _delete_hook(handler: HandlerBase, state: Any, body: dict[str, Any]) -> None:
    index, id_error = _resolve_index(state, body.get("id"))
    if id_error or index is None:
        _fail(handler, 404, "hook_not_found", id_error or "hook not found")
        return
    removed = state.cfg.hooks[index]
    new_hooks = [
        hook for position, hook in enumerate(state.cfg.hooks) if position != index
    ]
    try:
        _commit_hooks(state, new_hooks)
    except SparkError as exc:
        _fail(handler, 400, "hooks_rejected", str(exc))
        return
    except Exception:
        _fail(handler, 500, "save_failed", "hooks update failed")
        return
    _mutation_response(handler, state, "delete", _hook_id(index), removed.event)


def handle_hooks(handler: HandlerBase, body: dict[str, Any]) -> None:
    state = _route_state(handler)
    if state is None:
        _fail(handler, 503, "state_unavailable", "web state is not ready")
        return
    action = str(body.get("action") or "list").strip()
    if action == "list":
        handler._json(200, {"ok": True, "data": _hooks_data(state)})
        return
    if action == "test":
        _test_hook(handler, state, body)
        return
    if action not in {"create", "update", "delete"}:
        _fail(handler, 400, "unknown_action", f"unknown hooks action: {action}")
        return

    with state.settings_lock:
        if not state.turn_lock.acquire(blocking=False):
            _fail(handler, 409, "agent_busy", "agent is busy")
            return
        try:
            if state.busy:
                _fail(handler, 409, "agent_busy", "agent is busy")
                return
            if action == "create":
                _create_hook(handler, state, body)
            elif action == "update":
                _update_hook(handler, state, body)
            else:
                _delete_hook(handler, state, body)
        finally:
            state.turn_lock.release()


__all__ = ["handle_hooks", "handle_hooks_get"]
