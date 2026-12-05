"""40-turn compaction benchmark.

The benchmark uses a deterministic compactor, so it measures the context
machinery (budget, boundary, microcompact, rehydration) rather than an LLM's
summary quality. Run it directly with::

    .venv/bin/python -m pytest tests/test_context_long_task.py -q -s

It fails if any sampled request exceeds the usable window, if key path/state
markers disappear from the final summary, or if the recent file rehydration
block does not reach the next request.
"""

from __future__ import annotations

import asyncio
import re
import time
from pathlib import Path

import spark.core.compact as _compact  # noqa: F401 - warm the lazy import
from spark.config import SparkConfig
from spark.core.loop import AgentLoop
from spark.models import ChatMessage, ToolCall
from spark.providers.mock import MockProvider
from spark.sandbox import WorkdirSandbox
from spark.store import SessionStore
from spark.tools.registry import ToolContext, ToolRegistry

_MARKER_RE = re.compile(r"KEEP_\d{2}")


class _DeterministicCompactor:
    """Preserve every KEEP marker and the latest active step."""

    async def summarize(self, messages, *, focus=""):  # type: ignore[no-untyped-def]
        text = "\n".join(str(m.content or "") for m in messages)
        markers = sorted(set(_MARKER_RE.findall(text)))
        latest = next((m for m in reversed(markers) if m), "KEEP_40")
        return (
            "## Objective\nShip the 40-turn context benchmark.\n\n"
            "## Important Details\n"
            + "\n".join(f"- {marker}" for marker in markers)
            + "\n\n## Work State\n- Completed: earlier turns\n"
            "- Active: verify the final window\n\n"
            f"## Next Move\nNEXT_MOVE: inspect {latest} and run the final regression.\n\n"
            "## Relevant Files\n- src/bench.py\n"
        )


def _loop(tmp_path: Path) -> AgentLoop:
    cfg = SparkConfig()
    cfg.provider.name = "mock"
    cfg.context.max_context_tokens = 12_000
    cfg.context.keep_recent_messages = 4
    cfg.context.compact_threshold = 0.85
    store = SessionStore(tmp_path / "s.db")
    sid = store.create_session(tmp_path, "mock")
    registry = ToolRegistry(ToolContext(sandbox=WorkdirSandbox(tmp_path), config=cfg))
    loop = AgentLoop(
        workdir=tmp_path,
        cfg=cfg,
        provider=MockProvider(),
        registry=registry,
        store=store,
        session_id=sid,
    )
    loop._compactor = _DeterministicCompactor()  # type: ignore[assignment]
    return loop


def _append(loop: AgentLoop, message: ChatMessage) -> None:
    # The benchmark isolates context machinery; persistence has its own tests.
    # Keeping the history in memory avoids SQLite fsync dominating the metric.
    loop._append_history(message)


def _run_benchmark(tmp_path: Path) -> dict:
    loop = _loop(tmp_path)
    source = tmp_path / "src" / "bench.py"
    source.parent.mkdir()
    source.write_text(
        "def important_path():\n    return 'KEEP_SOURCE'\n" + "z" * 6000,
        encoding="utf-8",
    )
    compactions: list[dict] = []
    sampled_used: list[int] = []
    sampled_limits: list[int] = []

    for turn in range(1, 41):
        marker = f"KEEP_{turn:02d}"
        _append(
            loop,
            ChatMessage(
                role="user",
                content=f"{marker}: continue the benchmark; inspect src/bench.py. " + "u" * 180,
            ),
        )
        if True:
            call = ToolCall(id=f"read-{turn}", name="read_file", arguments={"path": "src/bench.py"})
            _append(
                loop,
                ChatMessage(
                    role="assistant",
                    content="",
                    tool_calls=[call],
                ),
            )
            _append(
                loop,
                ChatMessage(
                    role="tool",
                    content="TOOL-" + "t" * 3000,
                ),
            )
            loop._record_touched_file(call, True)
        _append(
            loop,
            ChatMessage(
                role="assistant",
                content=f"{marker} completed. " + "a" * 180,
            ),
        )
        if turn % 8 == 0:
            event = asyncio.run(loop._maybe_compact(force=True, trigger="manual"))
            if event:
                compactions.append(event)
            loop._round_messages(None)
            build = loop._last_context
            sampled_used.append(build.used)
            sampled_limits.append(build.budget.usable)

    loop._round_messages(None)
    final = loop._last_context
    summary = next((m.content or "" for m in loop.history if m.role == "summary"), "")
    markers = set(_MARKER_RE.findall(summary))
    final_text = "\n".join(str(m.content or "") for m in final.messages)
    rehydrate = loop._rehydrate_block() or ""
    return {
        "turns": 40,
        "compactions": len(compactions),
        "microcompacted": sum(e.get("microcompacted_messages", 0) for e in compactions),
        "max_sampled_used": max(sampled_used),
        "max_sampled_limit": max(sampled_limits),
        "final_used": final.used,
        "final_limit": final.budget.usable,
        "summary_markers": len(markers),
        "has_first_marker": "KEEP_01" in markers,
        "has_last_marker": "KEEP_40" in final_text,
        "has_rehydrate": "<post_compact_files>" in rehydrate,
        "has_source": "KEEP_SOURCE" in rehydrate,
    }


def test_40_turn_compaction_benchmark(tmp_path: Path) -> None:
    started = time.perf_counter()
    metrics = _run_benchmark(tmp_path)
    elapsed = time.perf_counter() - started

    assert metrics["turns"] == 40
    assert metrics["compactions"] >= 5
    assert metrics["microcompacted"] > 0
    assert metrics["has_first_marker"]
    assert metrics["has_last_marker"]
    assert metrics["summary_markers"] >= 20
    assert metrics["has_rehydrate"]
    assert metrics["has_source"]
    assert metrics["max_sampled_used"] <= metrics["max_sampled_limit"]
    assert metrics["final_used"] <= metrics["final_limit"]
    assert elapsed < 2.0, f"benchmark too slow: {elapsed:.2f}s"

    print(
        "\ncontext-40-turn benchmark: "
        f"{metrics['compactions']} compactions, "
        f"{metrics['microcompacted']} microcompacted messages, "
        f"final {metrics['final_used']}/{metrics['final_limit']} tokens, "
        f"{elapsed:.2f}s"
    )
