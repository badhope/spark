"""Small-window tool schemas must leave room for the actual prompt."""

from __future__ import annotations

from pathlib import Path

from spark.config import SparkConfig
from spark.core.loop import AgentLoop
from spark.models import ToolCall
from spark.providers.mock import MockProvider
from spark.sandbox import WorkdirSandbox
from spark.store import SessionStore
from spark.tools.registry import ToolContext, ToolRegistry


def _loop(tmp_path: Path, window: int, provider=None) -> AgentLoop:
    cfg = SparkConfig()
    cfg.provider.name = "mock"
    cfg.context.max_context_tokens = window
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


def test_schema_budget_keeps_full_surface_for_normal_window(tmp_path: Path) -> None:
    loop = _loop(tmp_path, 32_768)
    full = loop.registry.schemas()
    assert loop._request_schemas() == full
    assert loop._tool_overhead() < loop._request_tool_budget()


def test_schema_budget_filters_and_keeps_core_tools(tmp_path: Path) -> None:
    loop = _loop(tmp_path, 8_000)
    full = loop.registry.schemas()
    selected = loop._request_schemas()
    names = {(s.get("function") or {}).get("name") for s in selected}

    assert len(selected) < len(full)
    assert {"read_file", "write_file", "run_shell", "run_tests"} <= names
    assert loop._tool_overhead() <= loop._request_tool_budget()
    # The registry itself is untouched: hidden tools still exist for later
    # turns, and the provider only sees the filtered view.
    assert loop.registry.schemas() == full

    view = loop._context_view()
    assert view["input_limit"] > 0
    assert view["tool_count"] == len(selected)
    assert view["tool_total"] == len(full)
    tools = next(s for s in view["segments"] if s["kind"] == "tools")
    assert tools["tokens"] == loop._tool_overhead()

    hidden = next(
        str((s.get("function") or {}).get("name"))
        for s in full
        if (s.get("function") or {}).get("name") not in names
    )
    error = loop._validation_error(ToolCall(id="hidden", name=hidden, arguments={}))
    assert error and error["code"] == "unknown_tool"


def test_provider_receives_the_budgeted_surface(tmp_path: Path) -> None:
    seen: list[list[dict]] = []

    class Capture(MockProvider):
        async def stream(self, messages, tools, effort=None):  # type: ignore[no-untyped-def]
            seen.append(list(tools))
            async for delta in super().stream(messages, tools, effort=effort):
                yield delta

    loop = _loop(tmp_path, 8_000, provider=Capture())
    list(loop.iter_turn_sync("hello"))
    assert seen
    assert len(seen[-1]) < len(loop.registry.schemas())
    assert loop._tool_overhead() <= loop._request_tool_budget()


def test_schema_budget_never_exceeds_cap_at_tiny_windows(tmp_path: Path) -> None:
    for window in (12_000, 8_000, 4_000, 200):
        loop = _loop(tmp_path / str(window), window)
        selected = loop._request_schemas()
        assert loop._tool_overhead() <= loop._request_tool_budget()
        assert all((s.get("function") or {}).get("name") for s in selected)


def test_schema_budget_zero_returns_no_tools(tmp_path: Path) -> None:
    loop = _loop(tmp_path, 32_768)
    assert loop.registry.schemas_for_budget(0) == []
    assert loop.registry.schemas_for_budget(-1) == []
