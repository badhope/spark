"""HTTP surface for the idle agent-task queue."""
from __future__ import annotations

import json
import os
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from spark.web._httpbase import HandlerBase
from spark.web._routing import _route_state


def _queue_create(handler: HandlerBase, state, queue, body: dict) -> None:
    prompt = str(body.get("prompt") or "").strip()
    if not prompt:
        handler._json(400, {"error": "prompt is required"})
        return
    kind = str(body.get("kind") or "agent").strip().lower()
    if kind not in {"agent", "autopilot"}:
        handler._json(400, {"error": "kind must be agent or autopilot"})
        return
    options = body.get("options")
    if options is None:
        options = {}
    if not isinstance(options, dict):
        handler._json(400, {"error": "options must be an object"})
        return
    # Autopilot limits are copied explicitly so the queue row remains
    # self-contained even if the caller later changes its defaults.
    if kind == "autopilot":
        for key in (
            "max_turns", "turn_timeout_sec", "task_timeout_sec",
            "test_timeout_sec", "max_cost_usd", "resume",
        ):
            if key in body and key not in options:
                options[key] = body[key]
    try:
        task = queue.enqueue(
            prompt,
            title=str(body.get("title") or ""),
            workdir=str(body.get("workdir") or state.workdir),
            priority=int(body.get("priority") or 0),
            kind=kind,
            options=options,
        )
    except (ValueError, TypeError) as exc:
        handler._json(400, {"error": str(exc)})
        return
    handler._json(200, {"ok": True, "task": task})


def _handle_queue(handler: HandlerBase, body: dict) -> None:
    state = _route_state(handler)
    queue = getattr(state, "queue", None)
    if queue is None:
        handler._json(503, {"error": "task queue unavailable"})
        return
    action = str(body.get("action") or "list").strip()
    if action == "list":
        handler._json(200, queue.status())
        return
    if action == "create":
        _queue_create(handler, state, queue, body)
        return
    if action in {"pause", "resume"}:
        if action == "pause":
            queue.pause()
        else:
            queue.resume()
        handler._json(200, {"ok": True, "paused": queue.paused})
        return
    if action == "cancel":
        task_id = str(body.get("id") or "").strip()
        if not task_id:
            handler._json(400, {"error": "id is required"})
            return
        if not queue.cancel(task_id):
            handler._json(404, {"error": "unknown or already running task"})
            return
        handler._json(200, {"ok": True})
        return
    handler._json(400, {"error": "action must be list, create, pause, resume or cancel"})


def _pid_is_alive(pid: int) -> bool:
    """Cross-platform liveness probe; never signal the process on Windows."""
    if pid <= 0:
        return False
    if os.name != "nt":
        try:
            os.kill(pid, 0)
        except (OSError, ValueError):
            return False
        return True
    try:
        import ctypes

        kernel32 = ctypes.windll.kernel32
        handle = kernel32.OpenProcess(0x1000, False, pid)  # QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        try:
            code = ctypes.c_ulong()
            ok = kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
            return bool(ok) and code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    except Exception:
        return False


def _autopilot_run_summary(path, data: dict) -> dict:
    """Project one persisted AutopilotState into a small, safe view row.

    The API is a read-only run viewer: prompts and histories can be large and
    may contain user code, so the list only exposes status/metrics. The detail
    view adds the requirement and the last few turn summaries.
    """
    status = str(data.get("status") or "unknown")
    pid = int(data.get("pid") or 0)
    live = status == "running" and _pid_is_alive(pid)
    return {
        "id": path.stem,
        "run_id": data.get("run_id") or path.stem,
        "session_id": data.get("session_id") or "",
        "status": status,
        "phase": data.get("phase") or "",
        "turn": int(data.get("turn") or 0),
        "started_at": data.get("started_at"),
        "updated_at": data.get("updated_at"),
        "last_test_ok": bool(data.get("last_test_ok")),
        "last_test_command": data.get("last_test_command") or "",
        "last_summary": data.get("last_summary") or "",
        "last_error": data.get("last_error") or "",
        "total_cost_usd": float(data.get("total_cost_usd") or 0.0),
        "live": live,
    }


def handle_autopilot_runs(handler: HandlerBase) -> None:
    """GET /api/autopilot[?id=NAME] — read-only Autopilot run view.

    Runs are persisted under ``<workdir>/.spark/autopilot/*.json`` by the
    queue worker. This endpoint deliberately does not accept arbitrary paths;
    ``id`` is a filename stem inside that directory.
    """
    state = _route_state(handler)
    root = (Path(state.workdir) / ".spark" / "autopilot").resolve()
    query = parse_qs(urlparse(handler.path).query)
    run_id = (query.get("id", [""])[0] or "").strip()
    if run_id:
        if "/" in run_id or "\\" in run_id or run_id.startswith("."):
            handler._json(400, {"error": "invalid run id"})
            return
        path = (root / f"{run_id}.json").resolve()
        if path.parent != root:
            handler._json(400, {"error": "invalid run id"})
            return
        if not path.is_file():
            handler._json(404, {"error": "run not found"})
            return
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            handler._json(500, {"error": f"cannot read run: {exc}"})
            return
        view = _autopilot_run_summary(path, data)
        view["requirement"] = data.get("requirement") or ""
        view["last_test_output"] = data.get("last_test_output") or ""
        view["history"] = (data.get("history") or [])[-20:]
        handler._json(200, {"run": view})
        return
    runs: list[dict] = []
    if root.is_dir():
        for path in sorted(root.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            runs.append(_autopilot_run_summary(path, data))
    handler._json(200, {"runs": runs, "root": str(root)})
