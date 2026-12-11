"""Read-only eval scorecard surface.

Scorecards are produced by ``scripts/build_eval_scorecard.py`` from real
``run_autopilot_bench.py`` reports.  One curated card ships in the package so
the Evidence view is useful on a fresh install; users can add their own JSON
cards under ``<workdir>/.spark/evals`` and those override built-ins by id.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from spark.web._httpbase import HandlerBase
from spark.web._routing import _route_state

SCORECARD_ID_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,63}$")
MAX_CARDS = 50


def _builtin_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "evals" / "scorecards"


def _user_dir(handler: HandlerBase) -> Path:
    state = _route_state(handler)
    return (Path(state.workdir) / ".spark" / "evals").resolve()


def _read_card(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    card_id = str(data.get("id") or path.stem)
    if not SCORECARD_ID_RE.fullmatch(card_id):
        return None
    data["id"] = card_id
    return data


def _cards(handler: HandlerBase) -> dict[str, dict]:
    cards: dict[str, dict] = {}
    for root in (_builtin_dir(), _user_dir(handler)):
        if not root.is_dir():
            continue
        try:
            paths = sorted(root.glob("*.json"))
        except OSError:
            continue
        for path in paths:
            data = _read_card(path)
            if data is not None:
                cards[str(data["id"])] = data
    return cards


def _total_tokens(card: dict) -> int:
    tasks = card.get("tasks")
    if not isinstance(tasks, list):
        return 0
    return sum(
        int(task.get("total_tokens") or 0)
        for task in tasks
        if isinstance(task, dict)
    )


def _summary(card: dict) -> dict:
    recovery = card.get("recovery")
    return {
        "id": str(card.get("id") or ""),
        "label": str(card.get("label") or ""),
        "mode": str(card.get("mode") or ""),
        "model": str(card.get("model") or ""),
        "generated_at": str(card.get("generated_at") or ""),
        "pass_at_1": card.get("pass_at_1"),
        "passed": int(card.get("passed") or 0),
        "total": int(card.get("total") or 0),
        "interventions": int(card.get("interventions") or 0),
        "total_tokens": _total_tokens(card),
        "cost_usd": card.get("cost_usd"),
        "recovery_ok": bool(isinstance(recovery, dict) and recovery.get("passed")),
    }


def handle_evals(handler: HandlerBase) -> None:
    """GET /api/evals[?id=ID] — read-only eval scorecards."""
    cards = _cards(handler)
    query = parse_qs(urlparse(handler.path).query)
    card_id = (query.get("id", [""])[0] or "").strip()
    if card_id:
        if not SCORECARD_ID_RE.fullmatch(card_id):
            handler._json(400, {"error": "invalid scorecard id"})
            return
        card = cards.get(card_id)
        if card is None:
            handler._json(404, {"error": "scorecard not found"})
            return
        handler._json(200, {"scorecard": card, "summary": _summary(card)})
        return
    rows = [_summary(card) for card in cards.values()]
    rows.sort(key=lambda row: str(row.get("generated_at") or ""), reverse=True)
    handler._json(200, {"scorecards": rows[:MAX_CARDS]})
