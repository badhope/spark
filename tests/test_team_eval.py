"""Pure tests for the team-eval runner protocol (no model calls)."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def test_parse_team_events_extracts_members_usage_and_tool_count() -> None:
    mod = _load("run_team_eval")
    events = [
        {"type": "team_start", "data": {"team_id": "abcdef123456", "mode": "sequential"}},
        {"type": "tool_start", "tool_call": {"id": "t1", "name": "read_file"}},
        {"type": "tool_start", "tool_call": {"id": "t2", "name": "shell"}},
        {
            "type": "team_end",
            "data": {
                "team_id": "abcdef123456",
                "mode": "sequential",
                "members": [
                    {"index": 0, "agent": "implementer", "ok": True},
                    {"index": 1, "agent": "verifier", "ok": True},
                ],
                "errors": [],
                "usage": {"input_tokens": 120, "output_tokens": 12},
            },
        },
        {"type": "turn_end", "data": {"usage": {"input_tokens": 200}}},
        {"type": "final", "text": "done"},
    ]
    parsed = mod.parse_events("\n".join(json.dumps(event) for event in events))
    assert parsed["team_called"] is True
    assert parsed["team_id"] == "abcdef123456"
    assert parsed["team_mode"] == "sequential"
    assert parsed["team_members"][1]["agent"] == "verifier"
    assert parsed["members_ok"] is True
    assert parsed["tool_calls"] == 2
    assert parsed["team_usage"]["input_tokens"] == 120
    assert parsed["final"] == "done"


def test_build_prompt_requires_team_and_mode() -> None:
    mod = _load("run_team_eval")
    prompt = mod.build_prompt("fix it", "parallel")
    assert "`team`" in prompt
    assert "mode 固定为 `parallel`" in prompt
    assert prompt.count("`implementer`：") == 2
    assert "不要放 verifier" in prompt


def test_matrix_aggregate_is_computed_from_cells() -> None:
    mod = _load("run_team_matrix")
    cells = [
        {"config_label": "a", "model_config": "a", "mode": "sequential", "passed": True, "team_called": True, "seconds": 10, "team_usage": {"input_tokens": 100, "output_tokens": 10}},
        {"config_label": "a", "model_config": "a", "mode": "sequential", "passed": False, "team_called": True, "seconds": 20, "team_usage": {"input_tokens": 50, "output_tokens": 5}},
    ]
    summary = mod._aggregate(cells)
    row = summary["a::sequential"]
    assert row["cells"] == 2 and row["passed"] == 1
    assert row["pass_at_1"] == 0.5
    assert row["input_tokens"] == 150


def test_matrix_scorecard_keeps_cells_and_marks_partial() -> None:
    mod = _load("build_team_matrix_scorecard")
    matrix = {
        "cells": [
            {"config_label": "m1", "mode": "sequential", "task": "a", "passed": True, "team_called": True, "team_mode": "sequential", "team_usage": {"input_tokens": 10, "output_tokens": 2}, "team_members": [{"agent": "x"}]},
            {"config_label": "m2", "mode": "parallel", "task": "b", "passed": False, "team_called": False, "team_usage": {}, "team_members": []},
        ]
    }
    card = mod.build(matrix, scorecard_id="x", label="x")
    assert card["total"] == 2 and card["passed"] == 1
    assert card["pass_at_1"] == 0.5
    assert card["models"] == ["m1", "m2"]
    assert len(card["tasks"]) == 2
    assert card["tasks"][0]["id"] == "m1 / sequential / a"
    assert card["tasks"][1]["failure_class"] == "team_not_used"


def test_eval_gate_rejects_empty_and_low_cards() -> None:
    mod = _load("check_eval_gate")
    assert mod.check({"total": 0, "passed": 0, "pass_at_1": None})
    assert mod.check({"total": 3, "passed": 2, "pass_at_1": 0.667}, min_pass_at_1=1.0)
    assert mod.check({"total": 3, "passed": 3, "pass_at_1": 1.0}) == []
    assert mod.check(
        {"total": 1, "passed": 1, "pass_at_1": 1.0, "tasks": [{"kind": "single"}]},
        require_team=True,
    )
