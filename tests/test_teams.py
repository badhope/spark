"""Agent Teams v1: spec validation, prompts, ledger and the real tool path.

The runtime contract under test:

* a team is 2-4 *declared* specialists, never anonymous workers;
* parallel members get disjoint briefs and no teammate summaries;
* sequential members receive every completed teammate summary;
* the parent writes one ledger, and a team tool call returns per-member output.
"""
from __future__ import annotations

import asyncio
import json
from pathlib import Path

import pytest

from spark.config import AgentConfig, SparkConfig
from spark.core.team_runner import _capture_tool_event
from spark.models import ChatDelta, ToolCall
from spark.providers.mock import MockProvider
from spark.sandbox import WorkdirSandbox
from spark.store import SessionStore
from spark.teams import (
    TeamSpecError,
    build_member_prompt,
    collect_team_spec,
    new_team_id,
    utc_now,
    write_team_ledger,
)
from spark.tools.registry import ToolContext, ToolRegistry


def _write_agent(wd: Path, name: str, body: str) -> None:
    directory = wd / ".claude" / "agents"
    directory.mkdir(parents=True, exist_ok=True)
    (directory / f"{name}.md").write_text(
        "---\n"
        f"name: {name}\n"
        f"description: {name} specialist\n"
        "when_to_use: team work\n"
        "tools: read_file, grep\n"
        "---\n"
        f"{body}\n",
        encoding="utf-8",
    )


def _spec(tmp_path: Path):
    _write_agent(tmp_path, "backend", "You own backend modules.")
    _write_agent(tmp_path, "tester", "You own verification.")
    return collect_team_spec(
        tmp_path,
        {
            "goal": "Make checkout tests pass",
            "shared_context": "Only touch src/shop and tests/shop.",
            "members": [
                {"agent": "backend", "brief": "Fix the cart total calculation."},
                {"agent": "tester", "brief": "Add regression tests for the cart total."},
            ],
        },
    )


def test_collect_team_spec_resolves_declared_members(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    assert spec.goal == "Make checkout tests pass"
    assert spec.mode == "parallel"
    assert [m.agent.name for m in spec.members] == ["backend", "tester"]
    assert spec.members[0].brief.startswith("Fix the cart")


@pytest.mark.parametrize(
    ("members", "message"),
    [
        ([{"agent": "backend", "brief": "only one"}], "2-4 members"),
        (
            [
                {"agent": "backend", "brief": "a"},
                {"agent": "tester", "brief": "b"},
                {"agent": "backend", "brief": "c"},
                {"agent": "tester", "brief": "d"},
                {"agent": "backend", "brief": "e"},
            ],
            "2-4 members",
        ),
        (
            [
                {"agent": "backend", "brief": "a"},
                {"agent": "ghost", "brief": "b"},
            ],
            "unknown declared agent",
        ),
        (
            [
                {"agent": "backend", "brief": "a"},
                {"agent": "", "brief": "b"},
            ],
            "agent required",
        ),
    ],
)
def test_collect_team_spec_rejects_bad_members(
    tmp_path: Path, members: list[dict], message: str
) -> None:
    _write_agent(tmp_path, "backend", "backend")
    _write_agent(tmp_path, "tester", "tester")
    with pytest.raises(TeamSpecError, match=message):
        collect_team_spec(tmp_path, {"goal": "g", "members": members})


def test_collect_team_spec_rejects_bad_mode_and_long_context(tmp_path: Path) -> None:
    _write_agent(tmp_path, "backend", "backend")
    _write_agent(tmp_path, "tester", "tester")
    with pytest.raises(TeamSpecError, match="mode"):
        collect_team_spec(
            tmp_path,
            {
                "goal": "g",
                "mode": "broadcast",
                "members": [
                    {"agent": "backend", "brief": "a"},
                    {"agent": "tester", "brief": "b"},
                ],
            },
        )
    with pytest.raises(TeamSpecError, match="shared_context is too long"):
        collect_team_spec(
            tmp_path,
            {
                "goal": "g",
                "shared_context": "x" * 12_001,
                "members": [
                    {"agent": "backend", "brief": "a"},
                    {"agent": "tester", "brief": "b"},
                ],
            },
        )


def test_build_member_prompt_parallel_has_own_brief_and_no_prior(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    prompt = build_member_prompt(spec, spec.members[0])
    assert "Make checkout tests pass" in prompt
    assert "Only touch src/shop" in prompt
    assert "Fix the cart total calculation." in prompt
    assert "completed_by_teammates" not in prompt
    assert 'agent="backend"' in prompt


def test_build_member_prompt_sequential_carries_prior_summary(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    prompt = build_member_prompt(
        spec,
        spec.members[1],
        prior_summaries=[(spec.members[0], "changed cart.py; 12 tests pass")],
    )
    assert "completed_by_teammates" in prompt
    assert "backend" in prompt
    assert "changed cart.py; 12 tests pass" in prompt
    assert "不要重复" in prompt


def test_write_team_ledger_records_members_and_is_scoped(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    team_id = new_team_id()
    path = write_team_ledger(
        tmp_path,
        team_id=team_id,
        spec=spec,
        entries=[
            {
                "index": 0,
                "summary": "backend done",
                "ok": True,
                "error": "",
                "tools": [
                    {"name": "write_file", "ok": True},
                    {"name": "run_tests", "ok": False},
                ],
            },
            {"index": 1, "summary": "tests added", "ok": True, "error": ""},
        ],
        errors=[],
        started_at=utc_now(),
        finished_at=utc_now(),
    )
    assert path == tmp_path / ".spark" / "teams" / f"{team_id}.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["team_id"] == team_id
    assert payload["goal"] == "Make checkout tests pass"
    assert [m["agent"] for m in payload["members"]] == ["backend", "tester"]
    assert all(m["ok"] for m in payload["members"])
    assert all("usage" in m for m in payload["members"])
    assert payload["members"][0]["tools"] == [
        {"name": "write_file", "ok": True},
        {"name": "run_tests", "ok": False},
    ]
    assert payload["members"][1]["tools"] == []


def test_write_team_ledger_rejects_traversal_team_id(tmp_path: Path) -> None:
    spec = _spec(tmp_path)
    with pytest.raises(TeamSpecError, match="invalid team id"):
        write_team_ledger(
            tmp_path,
            team_id="../../escape",
            spec=spec,
            entries=[],
            errors=[],
            started_at=utc_now(),
            finished_at=utc_now(),
        )


class RecordingMock(MockProvider):
    """MockProvider that also records the user-facing prompt of each call."""

    def __init__(self, rounds: list[list[ChatDelta]]) -> None:
        super().__init__(rounds=rounds)
        self.user_prompts: list[str] = []

    async def stream(self, messages, tools, effort: str | None = None):
        self.user_prompts.append(
            "\n".join(
                msg.content or "" for msg in messages if msg.role == "user"
            )
        )
        async for delta in super().stream(messages, tools, effort):
            yield delta


def _make_loop(tmp_path: Path, provider: MockProvider):
    cfg = SparkConfig(
        provider={"name": "mock", "model": "mock"},
        agent=AgentConfig(
            sandbox_mode="workspace", approval="full-auto", max_tool_rounds=10
        ),
    )
    store = SessionStore(":memory:")
    sid = store.create_session(tmp_path, "mock", title="team")
    ctx = ToolContext(sandbox=WorkdirSandbox(tmp_path, cfg), config=cfg)
    from spark.core.loop import AgentLoop

    loop = AgentLoop(
        workdir=tmp_path,
        cfg=cfg,
        provider=provider,  # type: ignore[arg-type]
        registry=ToolRegistry(ctx),
        store=store,
        session_id=sid,
    )
    return loop, store


def test_team_tool_parallel_runs_declared_members_and_writes_ledger(
    tmp_path: Path,
) -> None:
    _write_agent(tmp_path, "backend", "You own backend modules.")
    _write_agent(tmp_path, "tester", "You own verification.")
    provider = MockProvider(
        rounds=[
            [
                ChatDelta(
                    type="tool_call",
                    tool_call=ToolCall(
                        id="team1",
                        name="team",
                        arguments={
                            "goal": "Make checkout tests pass",
                            "members": [
                                {"agent": "backend", "brief": "Fix cart total."},
                                {"agent": "tester", "brief": "Add cart regression tests."},
                            ],
                        },
                    ),
                ),
                ChatDelta(type="end"),
            ],
            [ChatDelta(type="text", text="backend summary"), ChatDelta(type="end")],
            [ChatDelta(type="text", text="tester summary"), ChatDelta(type="end")],
            [ChatDelta(type="text", text="lead summary"), ChatDelta(type="end")],
        ]
    )
    loop, store = _make_loop(tmp_path, provider)

    async def collect():
        return [event async for event in loop.iter_turn("run the team")]

    events = asyncio.run(collect())
    starts = [e for e in events if e.type == "subtask_start"]
    ends = [e for e in events if e.type == "subtask_end"]
    team_ends = [e for e in events if e.type == "team_end"]
    tool_ends = [
        e
        for e in events
        if e.type == "tool_end" and e.tool_call and e.tool_call.name == "team"
    ]
    assert len(starts) == 2
    assert {e.data["agent"] for e in starts} == {"backend", "tester"}
    assert len(ends) == 2
    assert len(team_ends) == 1
    assert tool_ends and tool_ends[0].result is not None
    result = tool_ends[0].result
    assert result.ok
    payload = result.payload
    assert payload["mode"] == "parallel"
    assert {m["agent"] for m in payload["members"]} == {"backend", "tester"}
    assert all("usage" in m for m in payload["members"])
    assert "usage" in payload
    ledger = tmp_path / payload["ledger"]
    assert ledger.is_file()
    assert json.loads(ledger.read_text(encoding="utf-8"))["members"]
    store.close()


def test_team_tool_sequential_passes_prior_summary(tmp_path: Path) -> None:
    _write_agent(tmp_path, "backend", "You own backend modules.")
    _write_agent(tmp_path, "tester", "You own verification.")
    provider = RecordingMock(
        rounds=[
            [
                ChatDelta(
                    type="tool_call",
                    tool_call=ToolCall(
                        id="team2",
                        name="team",
                        arguments={
                            "goal": "Make checkout tests pass",
                            "mode": "sequential",
                            "members": [
                                {"agent": "backend", "brief": "Fix cart total."},
                                {"agent": "tester", "brief": "Verify the fix."},
                            ],
                        },
                    ),
                ),
                ChatDelta(type="end"),
            ],
            [ChatDelta(type="text", text="backend done: cart.py"), ChatDelta(type="end")],
            [ChatDelta(type="text", text="tester done: 12 passed"), ChatDelta(type="end")],
            [ChatDelta(type="text", text="lead summary"), ChatDelta(type="end")],
        ]
    )
    loop, store = _make_loop(tmp_path, provider)

    async def collect():
        return [event async for event in loop.iter_turn("run the team")]

    events = asyncio.run(collect())
    starts = [e for e in events if e.type == "subtask_start"]
    assert [e.data["agent"] for e in starts] == ["backend", "tester"]
    # The second child must have been handed the first child's summary.
    assert any(
        "backend done: cart.py" in prompt and "Verify the fix" in prompt
        for prompt in provider.user_prompts
    ), provider.user_prompts
    # Also check the observable ledger ordering and mode.
    team_ends = [e for e in events if e.type == "team_end"]
    assert team_ends and team_ends[0].data["mode"] == "sequential"
    tool_ends = [
        e
        for e in events
        if e.type == "tool_end" and e.tool_call and e.tool_call.name == "team"
    ]
    assert tool_ends and tool_ends[0].result is not None
    assert tool_ends[0].result.ok
    assert [m["summary"] for m in tool_ends[0].result.payload["members"]] == [
        "backend done: cart.py",
        "tester done: 12 passed",
    ]
    store.close()


def test_team_is_on_the_coding_surface_with_a_valid_schema() -> None:
    from spark.policy import EXECUTE_TOOLS
    from spark.tools.registry_base import CODING_TOOL_ALLOWLIST
    from spark.tools.registry_schemas.runtime_tool_schemas import runtime_tool_schemas

    assert "team" in CODING_TOOL_ALLOWLIST
    assert "team" in EXECUTE_TOOLS
    schemas = {s["function"]["name"]: s for s in runtime_tool_schemas()}
    team = schemas["team"]["function"]
    assert set(team["parameters"]["required"]) == {"goal", "members"}
    assert team["parameters"]["properties"]["mode"]["enum"] == [
        "parallel",
        "sequential",
    ]


def test_team_tool_unknown_agent_fails_before_spawning(tmp_path: Path) -> None:
    _write_agent(tmp_path, "backend", "You own backend modules.")
    provider = MockProvider(
        rounds=[
            [
                ChatDelta(
                    type="tool_call",
                    tool_call=ToolCall(
                        id="team3",
                        name="team",
                        arguments={
                            "goal": "g",
                            "members": [
                                {"agent": "backend", "brief": "a"},
                                {"agent": "ghost", "brief": "b"},
                            ],
                        },
                    ),
                ),
                ChatDelta(type="end"),
            ],
            [ChatDelta(type="text", text="lead summary"), ChatDelta(type="end")],
        ]
    )
    loop, store = _make_loop(tmp_path, provider)

    async def collect():
        return [event async for event in loop.iter_turn("run the team")]

    events = asyncio.run(collect())
    assert not [e for e in events if e.type == "subtask_start"]
    tool_ends = [
        e
        for e in events
        if e.type == "tool_end" and e.tool_call and e.tool_call.name == "team"
    ]
    assert tool_ends and tool_ends[0].result is not None
    assert not tool_ends[0].result.ok
    assert "unknown declared agent" in str(tool_ends[0].result.payload["error"])
    store.close()


def test_team_tool_trace_capture_is_member_scoped_and_capped() -> None:
    from types import SimpleNamespace

    traces: dict[int, list[dict]] = {}
    for i in range(52):
        _capture_tool_event(
            SimpleNamespace(
                type="tool_end",
                tool_call=SimpleNamespace(name=f"read_file_{i}"),
                result=SimpleNamespace(ok=True),
                data={"subtask_index": 1},
            ),
            traces,
        )
    _capture_tool_event(
        SimpleNamespace(
            type="tool_end",
            tool_call=SimpleNamespace(name="run_tests"),
            result=SimpleNamespace(ok=False),
            data={"subtask_index": 0},
        ),
        traces,
    )
    assert len(traces[1]) == 50
    assert traces[0] == [{"name": "run_tests", "ok": False}]
