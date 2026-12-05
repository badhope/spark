"""M2: context budget, deterministic builder, and overflow recovery."""
from __future__ import annotations

from pathlib import Path

import pytest

from spark.config import SparkConfig
from spark.core.context import _shrink_tool_messages, build_context, shrink_structured_summary
from spark.core.context_budget import ContextBudget, shrink_text
from spark.core.loop import AgentLoop
from spark.core.tokens import estimate_tokens
from spark.models import ChatDelta, ChatMessage, ToolCall
from spark.providers.mock import MockProvider
from spark.sandbox import WorkdirSandbox
from spark.store import SessionStore
from spark.tools.registry import ToolContext, ToolRegistry


def test_budget_reserves_output_and_compacts_below_window() -> None:
    cfg = SparkConfig()
    cfg.context.max_context_tokens = 32768
    budget = ContextBudget.from_cfg(cfg, tool_tokens=1200)
    assert budget.window == 32768
    assert budget.output_reserve == 3276
    assert budget.usable == 32768 - 3276
    assert budget.compact_at == int(budget.usable * cfg.context.compact_threshold)
    # A 200-token test model must not lose its whole window to a fixed reserve.
    cfg.context.max_context_tokens = 200
    tiny = ContextBudget.from_cfg(cfg)
    assert tiny.output_reserve == 0
    assert tiny.usable == 200


def test_shrink_text_hits_budget_and_keeps_both_ends() -> None:
    text = "head" * 2000
    clipped = shrink_text(text, 100)
    assert len(clipped) < len(text)
    assert estimate_tokens(clipped) <= 100
    assert clipped.startswith("head")
    assert clipped.endswith("head")


def test_build_context_keeps_current_turn_and_tool_pairs(tmp_path: Path) -> None:
    cfg = SparkConfig()
    cfg.agent.chat_only = True
    cfg.context.max_context_tokens = 4096
    history: list[ChatMessage] = []
    for i in range(20):
        history.append(ChatMessage(role="user", content=f"old {i} " + "x" * 600))
        history.append(ChatMessage(role="assistant", content=f"answer {i} " + "y" * 600))
    history.append(
        ChatMessage(
            role="assistant",
            content="",
            tool_calls=[ToolCall(id="tool-1", name="read_file", arguments={"path": "a.py"})],
        )
    )
    history.append(ChatMessage(role="tool", content="z" * 40000))
    history.append(ChatMessage(role="assistant", content="done"))
    history.append(ChatMessage(role="user", content="current turn"))

    build = build_context(workdir=tmp_path, cfg=cfg, history=history, tool_tokens=300)
    assert build.messages[-1].role == "user"
    assert build.messages[-1].content == "current turn"
    assert build.used <= build.budget.usable + 1, build.used
    assert build.segments and [s.kind for s in build.segments] == [
        "system",
        "project",
        "memory",
        "summary",
        "rehydrate",
        "history",
        "current",
        "tools",
    ]
    # Every retained tool row belongs to a contiguous assistant(tool_calls) block.
    for i, message in enumerate(build.messages):
        if message.role != "tool":
            continue
        j = i - 1
        while j >= 0 and build.messages[j].role == "tool":
            j -= 1
        assert j >= 0
        assert build.messages[j].role == "assistant"
        assert build.messages[j].tool_calls


def test_build_context_reports_tool_clipping(tmp_path: Path) -> None:
    cfg = SparkConfig()
    cfg.agent.chat_only = True
    cfg.context.max_context_tokens = 3000
    history = [
        ChatMessage(role="user", content="read this"),
        ChatMessage(
            role="assistant",
            content="",
            tool_calls=[ToolCall(id="t", name="read_file", arguments={"path": "big.txt"})],
        ),
        ChatMessage(role="tool", content="x" * 20000),
    ]
    build = build_context(workdir=tmp_path, cfg=cfg, history=history, tool_tokens=100)
    tool = next(m for m in build.messages if m.role == "tool")
    assert len(tool.content or "") < 20000
    assert any("tool outputs" in item for item in build.dropped)


def _long_structured_summary() -> str:
    return (
        "## Objective\n"
        + "Ship the context compaction upgrade. " * 40
        + "\n\n## Important Details\n"
        + "Keep auth stack traces and file paths. " * 120
        + "\n\n## Work State\n"
        + "- Completed: budget ledger\n- Active: compaction strategy\n" * 40
        + "\n\n## Next Move\n"
        + "NEXT_MOVE: run the focused compaction test, then deploy.\n\n"
        + "## Relevant Files\n"
        + "- src/spark/core/context.py\n- src/spark/core/compact.py\n"
        + "- web/src/components/ContextMeter.tsx\n"
    )


def test_structured_summary_budget_preserves_all_five_sections() -> None:
    text = _long_structured_summary()
    clipped = shrink_structured_summary(text, 240)
    assert estimate_tokens(clipped) <= 240
    for section in (
        "Objective",
        "Important Details",
        "Work State",
        "Next Move",
        "Relevant Files",
    ):
        assert f"## {section}" in clipped
    assert "NEXT_MOVE" in clipped
    assert "src/spark/core/context.py" in clipped


def test_structured_summary_extreme_budget_never_raises_or_empties() -> None:
    text = _long_structured_summary()
    for budget in (8, 16, 32, 64):
        clipped = shrink_structured_summary(text, budget)
        assert clipped.strip()
        # Headings are the hard floor; body text may legitimately disappear
        # before the summary becomes opaque, but a crash/empty string must not.
        assert "## Objective" in clipped


def test_build_context_does_not_cut_summary_tail(tmp_path: Path) -> None:
    cfg = SparkConfig()
    cfg.agent.chat_only = True
    cfg.context.max_context_tokens = 1600
    history = [
        ChatMessage(role="summary", content=_long_structured_summary()),
        ChatMessage(role="user", content="continue"),
    ]
    build = build_context(workdir=tmp_path, cfg=cfg, history=history, tool_tokens=100)
    summary = next(m for m in build.messages if m.role == "summary")
    for section in (
        "Objective",
        "Important Details",
        "Work State",
        "Next Move",
        "Relevant Files",
    ):
        assert f"## {section}" in (summary.content or "")
    assert "src/spark/core/context.py" in (summary.content or "")


def test_overflow_recovery_compacts_retries_and_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FlakyProvider(MockProvider):
        def __init__(self) -> None:
            super().__init__()
            self.seen: list[list[ChatMessage]] = []

        async def stream(self, messages, tools, effort=None):  # type: ignore[no-untyped-def]
            self.seen.append(messages)
            if len(self.seen) == 1:
                raise RuntimeError("maximum context length exceeded")
            yield ChatDelta(type="text", text="recovered")
            yield ChatDelta(type="end")

    async def fake_summarize(self, messages, **kwargs):  # type: ignore[no-untyped-def]
        return (
            "## Objective\nrecover\n\n## Important Details\n- context overflow\n\n"
            "## Work State\nretrying\n\n## Next Move\nanswer\n\n"
            "## Relevant Files\n- a.py\n"
        )

    monkeypatch.setattr("spark.core.compact.Compactor.summarize", fake_summarize)
    provider = FlakyProvider()
    cfg = SparkConfig()
    cfg.provider.name = "mock"
    cfg.context.max_context_tokens = 400
    cfg.context.keep_recent_messages = 2
    store = SessionStore(tmp_path / "s.db")
    sid = store.create_session(tmp_path, "mock")
    ctx = ToolContext(sandbox=WorkdirSandbox(tmp_path), config=cfg)
    loop = AgentLoop(
        workdir=tmp_path,
        cfg=cfg,
        provider=provider,
        registry=ToolRegistry(ctx),
        store=store,
        session_id=sid,
    )
    store.append_message(sid, ChatMessage(role="user", content="old question"))
    store.append_message(sid, ChatMessage(role="assistant", content="old answer"))
    loop.history = store.load_messages(sid)

    events = loop.iter_turn_sync("new question")
    types = [event.type for event in events]
    assert "compaction" in types
    assert "turn_error" not in types
    assert len(provider.seen) == 2
    assert provider.seen[-1][-1].role == "user"
    assert provider.seen[-1][-1].content == "new question"
    store.close()


def test_tool_result_batch_budget_waterfills_without_multiplying_cap() -> None:
    messages = [ChatMessage(role="tool", content=f"{i}" + "x" * 20000) for i in range(8)]
    out, clipped = _shrink_tool_messages(messages, cap=1000, total_cap=4000)
    assert clipped == 8
    assert sum(estimate_tokens(m.content or "") for m in out) <= 4000
    small = [ChatMessage(role="tool", content="ok" * 100) for _ in range(5)]
    out2, clipped2 = _shrink_tool_messages(small, cap=1000, total_cap=4000)
    assert clipped2 == 0
    assert [m.content for m in out2] == [m.content for m in small]
