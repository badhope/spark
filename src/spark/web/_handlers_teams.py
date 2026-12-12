"""Read-only HTTP surface for persisted Agent Teams ledgers.

Ledgers are written by the parent agent to ``<workdir>/.spark/teams/*.json``
after a team run.  This endpoint is deliberately a projection, not a file
server: ids are strict 12-hex strings, the resolved path must stay directly
inside the teams directory, and malformed rows are skipped rather than
turning the list into a 500.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from spark.web._httpbase import HandlerBase
from spark.web._routing import _route_state

TEAM_ID_RE = re.compile(r"^[0-9a-f]{12}$")
MAX_TEAMS = 200
GOAL_PREVIEW_CHARS = 240


def _as_text(value: object) -> str:
    return value if isinstance(value, str) else ""


def _usage_total(members: list[object]) -> dict[str, float]:
    """Sum numeric usage fields across members; unknown fields are ignored."""
    total: dict[str, float] = {}
    for member in members:
        if not isinstance(member, dict):
            continue
        usage = member.get("usage")
        if not isinstance(usage, dict):
            continue
        for key, value in usage.items():
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                total[key] = total.get(key, 0.0) + float(value)
    return total


def _team_summary(path: Path, data: dict) -> dict:
    members = data.get("members")
    member_list = members if isinstance(members, list) else []
    ok_count = sum(
        1
        for member in member_list
        if isinstance(member, dict) and member.get("ok") is True
    )
    member_count = len(member_list)
    if member_count == 0:
        status = "unknown"
    elif ok_count == member_count:
        status = "ok"
    elif ok_count == 0:
        status = "failed"
    else:
        status = "partial"
    errors = data.get("errors")
    tool_count = 0
    failed_tool_count = 0
    for member in member_list:
        if not isinstance(member, dict):
            continue
        tools = member.get("tools")
        if not isinstance(tools, list):
            continue
        for tool in tools:
            if not isinstance(tool, dict) or not tool.get("name"):
                continue
            tool_count += 1
            if tool.get("ok") is False:
                failed_tool_count += 1
    return {
        "team_id": _as_text(data.get("team_id")) or path.stem,
        "goal": _as_text(data.get("goal"))[:GOAL_PREVIEW_CHARS],
        "mode": _as_text(data.get("mode")),
        "started_at": _as_text(data.get("started_at")),
        "finished_at": _as_text(data.get("finished_at")),
        "member_count": member_count,
        "ok_count": ok_count,
        "status": status,
        "error_count": len(errors) if isinstance(errors, list) else 0,
        "tool_count": tool_count,
        "failed_tool_count": failed_tool_count,
        "usage": _usage_total(member_list),
    }


def _mtime(path: Path) -> float:
    try:
        return path.stat().st_mtime
    except OSError:
        return 0.0


def _read_ledger(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _teams_root(handler: HandlerBase) -> Path:
    state = _route_state(handler)
    return (Path(state.workdir) / ".spark" / "teams").resolve()


def handle_teams(handler: HandlerBase) -> None:
    """GET /api/teams[?id=TEAM_ID] — list or inspect team ledgers."""
    root = _teams_root(handler)
    query = parse_qs(urlparse(handler.path).query)
    team_id = (query.get("id", [""])[0] or "").strip()

    if team_id:
        if not TEAM_ID_RE.fullmatch(team_id):
            handler._json(400, {"error": "invalid team id"})
            return
        path = (root / f"{team_id}.json").resolve()
        if path.parent != root:
            handler._json(400, {"error": "invalid team id"})
            return
        if not path.is_file():
            handler._json(404, {"error": "team not found"})
            return
        data = _read_ledger(path)
        if data is None:
            handler._json(500, {"error": "cannot read team ledger"})
            return
        handler._json(200, {"team": data, "summary": _team_summary(path, data)})
        return

    teams: list[dict] = []
    if root.is_dir():
        paths = [
            path
            for path in root.glob("*.json")
            if TEAM_ID_RE.fullmatch(path.stem)
        ]
        paths.sort(key=_mtime, reverse=True)
        for path in paths[:MAX_TEAMS]:
            data = _read_ledger(path)
            if data is not None:
                teams.append(_team_summary(path, data))
    handler._json(200, {"teams": teams})
