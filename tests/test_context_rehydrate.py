from __future__ import annotations

import json
from pathlib import Path

import pytest

from spark.config import SparkConfig
from spark.core.loop import AgentLoop
from spark.models import ChatMessage, ToolCall, ToolResult
from spark.providers.mock import MockProvider
from spark.sandbox import WorkdirSandbox
from spark.store import SessionStore
from spark.tools.registry import ToolContext, ToolRegistry


def _loop(tmp_path: Path, provider=None, **context_overrides) -> AgentLoop:
    cfg = SparkConfig()
    cfg.provider.name = "mock"
    for key, value in context_overrides.items():
        setattr(cfg.context, key, value)
    store = SessionStore(tmp_path / "s.db")
    sid = store.create_session(tmp_path, "mock")
    registry = ToolRegistry(ToolContext(sandbox=WorkdirSandbox(tmp_path), config=cfg))
    return AgentLoop(
        workdir=tmp_path,
        cfg=cfg,
        provider=provider or MockProvider(),
        registry=registry,
        store=store,
        session_id=sid,
    )


def test_post_compact_block_contains_recent_file_and_bounds_size(tmp_path: Path) -> None:
    loop = _loop(tmp_path)
    source = tmp_path / "src" / "auth.py"
    source.parent.mkdir()
    source.write_text("def refresh_token():\n    return 'ok'\n" + "x" * 10_000, encoding="utf-8")
    loop._record_touched_file(
        ToolCall(id="c1", name="read_file", arguments={"path": "src/auth.py"}),
        True,
    )
    snapshot = loop._snapshot_recent_files()
    block = loop._build_post_compact_block(snapshot)
    assert "<post_compact_files>" in block
    assert "src/auth.py（读取）" in block
    assert "def refresh_token" in block
    assert len(block) <= 24_512
    assert block.count("…[truncated]") >= 1


def test_failed_or_unknown_tools_are_not_rehydrated(tmp_path: Path) -> None:
    loop = _loop(tmp_path)
    source = tmp_path / "a.py"
    source.write_text("print(1)\n", encoding="utf-8")
    loop._record_touched_file(
        ToolCall(id="c1", name="read_file", arguments={"path": "a.py"}), False
    )
    assert loop._snapshot_recent_files() == []
    loop._record_touched_file(
        ToolCall(id="c2", name="run_shell", arguments={"path": "a.py"}), True
    )
    assert loop._snapshot_recent_files() == []


@pytest.mark.asyncio
async def test_manual_compaction_rehydrates_file_and_next_round_injects_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "auth.py"
    source.write_text("def login():\n    return 'token'\n", encoding="utf-8")
    loop = _loop(tmp_path, keep_recent_messages=2, max_context_tokens=32_000)

    async def fake_summarize(self, messages, *, focus=""):
        return (
            "## Objective\nFix login\n## Important Details\nrefresh token\n"
            "## Work State\n- Active: auth\n## Next Move\nPatch auth.py\n"
            "## Relevant Files\n- auth.py"
        )

    monkeypatch.setattr("spark.core.compact.Compactor.summarize", fake_summarize)
    for i in range(4):
        loop.store.append_message(loop.session_id, ChatMessage(role="user", content=f"q{i}"))
        loop.store.append_message(loop.session_id, ChatMessage(role="assistant", content=f"a{i}"))
    loop.history = loop.store.load_messages(loop.session_id)
    loop._record_touched_file(
        ToolCall(id="c1", name="read_file", arguments={"path": "auth.py"}),
        True,
    )
    compacted = await loop._maybe_compact(force=True, focus="keep auth", trigger="manual")
    assert compacted is not None
    assert compacted["rehydrate_files"] == 1
    assert compacted["rehydrate_tokens"] > 0
    assert "<post_compact_files>" in (loop._rehydrate_block() or "")
    messages = loop._round_messages(None)
    assert any("post_compact_files" in (m.content or "") for m in messages)
    # The manual focus survives into the summary prompt (asserted by the
    # compaction suite); here verify the event is labelled correctly.
    assert compacted["trigger"] == "manual"
    assert compacted["focus"] == "keep auth"


@pytest.mark.asyncio
async def test_large_tool_output_spills_and_read_file_never_spills(tmp_path: Path) -> None:
    loop = _loop(tmp_path, max_context_tokens=32_000)
    payload = {"stdout": "Z" * 20_000, "exit_code": 0}
    call = ToolCall(id="c1", name="run_shell", arguments={"command": "pytest -q"})
    result = ToolResult(ok=True, payload=payload)
    await loop._persist_tool(call, 1, result, "allow")

    last = loop.history[-1]
    pointer = json.loads(last.content or "{}")
    assert pointer["spilled"] is True
    assert pointer["path"].startswith(".spark/tool-outputs/")
    assert pointer["preview_chars"] == 2_000
    assert len(pointer["preview"]) == 2_001  # 2000 chars + ellipsis
    spill = Path(tmp_path) / pointer["path"]
    assert spill.is_file()
    assert spill.stat().st_mode & 0o777 == 0o600
    assert spill.parent.stat().st_mode & 0o777 == 0o700
    stored = json.loads(spill.read_text(encoding="utf-8"))
    assert stored["payload"]["stdout"] == payload["stdout"]
    assert stored["tool"] == "run_shell"

    read_call = ToolCall(id="c2", name="read_file", arguments={"path": "big.txt"})
    read_result = ToolResult(ok=True, payload={"content": "Q" * 20_000})
    await loop._persist_tool(read_call, 2, read_result, "allow")
    assert json.loads(loop.history[-1].content or "{}").get("content", "").startswith("Q" * 100)


@pytest.mark.asyncio
async def test_rehydrate_block_expires(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    loop = _loop(tmp_path)
    loop._post_compact_files_block = "<post_compact_files>old</post_compact_files>"
    loop._post_compact_files_at = 0
    monkeypatch.setattr("spark.core.context_window.time.monotonic", lambda: 10_000)
    assert loop._rehydrate_block() is None
    assert loop._post_compact_files_block is None
