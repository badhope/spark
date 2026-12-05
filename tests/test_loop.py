import asyncio
from pathlib import Path

import pytest

from spark.config import SparkConfig
from spark.core.loop import AgentLoop
from spark.models import (
    ApprovalDecision,
    ApprovalRequest,
    ChatDelta,
    ChatMessage,
    ToolCall,
    ToolResult,
)
from spark.providers.mock import MockProvider
from spark.sandbox import WorkdirSandbox
from spark.store import SessionStore
from spark.tools.registry import ToolContext, ToolRegistry


def _loop(tmp_path: Path, provider: MockProvider, approval: str = "full-auto", max_rounds: int = 30, approver=None) -> AgentLoop:
    cfg = SparkConfig()
    cfg.provider.name = "mock"
    cfg.agent.approval = approval
    cfg.agent.max_tool_rounds = max_rounds
    store = SessionStore(tmp_path / "s.db")
    sid = store.create_session(tmp_path, "mock")
    ctx = ToolContext(sandbox=WorkdirSandbox(tmp_path), config=cfg)
    registry = ToolRegistry(ctx)
    return AgentLoop(
        workdir=tmp_path,
        cfg=cfg,
        provider=provider,
        registry=registry,
        store=store,
        session_id=sid,
        approver=approver,
    )


@pytest.mark.asyncio
async def test_loop_tool_then_final(tmp_path: Path) -> None:
    provider = MockProvider(
        rounds=[
            [
                ChatDelta(type="tool_call", tool_call=ToolCall(id="c1", name="list_dir", arguments={"path": "."})),
                ChatDelta(type="end"),
            ],
            [ChatDelta(type="text", text="listed"), ChatDelta(type="end")],
        ]
    )
    loop = _loop(tmp_path, provider)
    events = await loop.run("list files")
    types = [e.type for e in events]
    assert "tool_start" in types
    assert "tool_end" in types
    assert types[-1] == "turn_end"
    assert provider.calls == 2
    messages = loop.store.load_messages(loop.session_id)
    assert any(m.role == "tool" for m in messages)


@pytest.mark.asyncio
async def test_empty_final_round_gets_visible_fallback(tmp_path: Path) -> None:
    """模型只回工具调用、最终不产出文本时，不能把聊天区留成空白。"""
    provider = MockProvider(
        rounds=[
            [
                ChatDelta(type="tool_call", tool_call=ToolCall(id="c1", name="list_dir", arguments={"path": "."})),
                ChatDelta(type="end"),
            ],
            [ChatDelta(type="end")],
        ]
    )
    loop = _loop(tmp_path, provider)
    events = await loop.run("check the workspace")
    assert events[-1].type == "turn_end"
    assert "没有生成可见回复" in events[-1].text
    messages = loop.store.load_messages(loop.session_id)
    assert messages[-1].role == "assistant"
    assert "没有生成可见回复" in (messages[-1].content or "")


@pytest.mark.asyncio
async def test_max_tool_rounds(tmp_path: Path) -> None:
    call = ChatDelta(type="tool_call", tool_call=ToolCall(id="c1", name="list_dir", arguments={"path": "."}))
    provider = MockProvider(rounds=[[call, ChatDelta(type="end")] for _ in range(5)])
    loop = _loop(tmp_path, provider, max_rounds=2)
    events = await loop.run("loop forever")
    assert events[-1].type == "turn_error"
    assert (events[-1].data or {}).get("error", {}).get("code") == "tool_loop_limit"


@pytest.mark.asyncio
async def test_deny_continues_loop(tmp_path: Path) -> None:
    async def deny(_req: ApprovalRequest) -> ApprovalDecision:
        return ApprovalDecision(tool_call_id=_req.tool_call.id, action="deny")

    provider = MockProvider(
        rounds=[
            [
                ChatDelta(
                    type="tool_call",
                    tool_call=ToolCall(id="c1", name="write_file", arguments={"path": "x.txt", "content": "no"}),
                ),
                ChatDelta(type="end"),
            ],
            [ChatDelta(type="text", text="ok skipped"), ChatDelta(type="end")],
        ]
    )
    loop = _loop(tmp_path, provider, approval="suggest", approver=deny)
    events = await loop.run("write x")
    assert not (tmp_path / "x.txt").exists()
    denied = [e for e in events if e.type == "tool_end"][0]
    assert denied.result and denied.result.payload.get("error") == "denied by user"
    assert events[-1].type == "turn_end"


@pytest.mark.asyncio
async def test_readonly_batch_runs_calls_concurrently(tmp_path: Path, monkeypatch) -> None:
    loop = _loop(tmp_path, MockProvider())
    active = 0
    peak = 0

    async def fake_execute(call: ToolCall) -> ToolResult:
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.02)
        active -= 1
        return ToolResult(ok=True, payload={"path": call.arguments.get("path", "")})

    monkeypatch.setattr(loop.registry, "execute", fake_execute)
    msg_id = loop.store.append_message(
        loop.session_id, ChatMessage(role="assistant", content="read both")
    )
    calls = [
        ToolCall(id="c1", name="read_file", arguments={"path": "a.py"}),
        ToolCall(id="c2", name="read_file", arguments={"path": "b.py"}),
    ]
    events = [
        event
        async for event in loop._run_readonly_batch(
            calls, [{"action": "allow"}, {"action": "allow"}], msg_id
        )
    ]
    assert peak == 2
    assert [e.type for e in events] == ["tool_start", "tool_start", "tool_end", "tool_end"]
    persisted = [m for m in loop.store.load_messages(loop.session_id) if m.role == "tool"]
    assert [m.content for m in persisted] == ['{"path": "a.py"}', '{"path": "b.py"}']


@pytest.mark.asyncio
async def test_loop_parallel_read_round(tmp_path: Path, monkeypatch) -> None:
    provider = MockProvider(
        rounds=[
            [
                ChatDelta(type="tool_call", tool_call=ToolCall(id="c1", name="read_file", arguments={"path": "a.py"})),
                ChatDelta(type="tool_call", tool_call=ToolCall(id="c2", name="read_file", arguments={"path": "b.py"})),
                ChatDelta(type="end"),
            ],
            [ChatDelta(type="text", text="done"), ChatDelta(type="end")],
        ]
    )
    loop = _loop(tmp_path, provider)
    active = 0
    peak = 0

    async def fake_execute(call: ToolCall) -> ToolResult:
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.02)
        active -= 1
        return ToolResult(ok=True, payload={"path": call.arguments["path"], "content": "x"})

    monkeypatch.setattr(loop.registry, "execute", fake_execute)
    events = await loop.run("read both")
    assert peak == 2
    assert events[-1].type == "turn_end"
    tools = [m for m in loop.store.load_messages(loop.session_id) if m.role == "tool"]
    assert len(tools) == 2


@pytest.mark.asyncio
async def test_loop_routes_effort_by_task(tmp_path: Path) -> None:
    provider = MockProvider(rounds=[[ChatDelta(type="text", text="hi"), ChatDelta(type="end")]])
    loop = _loop(tmp_path, provider)
    await loop.run("你好")
    assert provider.efforts == ["low"]
    assert loop._effort_reason == "greeting"

    provider = MockProvider(rounds=[[ChatDelta(type="text", text="ok"), ChatDelta(type="end")]])
    loop = _loop(tmp_path, provider)
    await loop.run("重构 src/spark/core/loop.py 的并发执行，并跑 pytest 修复失败")
    assert provider.efforts == ["high"]
    assert loop._effort_reason == "complex"


@pytest.mark.asyncio
async def test_loop_escalates_after_tool_failure(tmp_path: Path) -> None:
    provider = MockProvider(
        rounds=[
            [
                ChatDelta(
                    type="tool_call",
                    tool_call=ToolCall(
                        id="c1", name="read_file", arguments={"path": "missing.txt"}
                    ),
                ),
                ChatDelta(type="end"),
            ],
            [
                ChatDelta(
                    type="tool_call",
                    tool_call=ToolCall(
                        id="c2", name="read_file", arguments={"path": "still-missing.txt"}
                    ),
                ),
                ChatDelta(type="end"),
            ],
            [ChatDelta(type="text", text="done"), ChatDelta(type="end")],
        ]
    )
    loop = _loop(tmp_path, provider)
    await loop.run("看看这个文件")
    assert provider.efforts == ["low", "low", "medium"]
    assert loop._effort_reason == "failure"


@pytest.mark.asyncio
async def test_loop_single_failure_does_not_escalate(tmp_path: Path) -> None:
    provider = MockProvider(
        rounds=[
            [
                ChatDelta(
                    type="tool_call",
                    tool_call=ToolCall(
                        id="c1", name="read_file", arguments={"path": "missing.txt"}
                    ),
                ),
                ChatDelta(type="end"),
            ],
            [ChatDelta(type="text", text="done"), ChatDelta(type="end")],
        ]
    )
    loop = _loop(tmp_path, provider)
    await loop.run("看看这个文件")
    assert provider.efforts == ["low", "low"]


@pytest.mark.asyncio
async def test_loop_fixed_effort_never_escalates(tmp_path: Path) -> None:
    provider = MockProvider(
        rounds=[
            [
                ChatDelta(
                    type="tool_call",
                    tool_call=ToolCall(
                        id="c1", name="read_file", arguments={"path": "missing.txt"}
                    ),
                ),
                ChatDelta(type="end"),
            ],
            [ChatDelta(type="text", text="done"), ChatDelta(type="end")],
        ]
    )
    loop = _loop(tmp_path, provider)
    loop._effort_override = "high"
    await loop.run("看看这个文件")
    assert provider.efforts == ["high", "high"]
    assert loop._effort_reason == "fixed"


@pytest.mark.asyncio
async def test_loop_skips_effort_when_model_declares_none(tmp_path: Path) -> None:
    from spark.capabilities import ModelCapabilities

    provider = MockProvider(
        rounds=[[ChatDelta(type="text", text="ok"), ChatDelta(type="end")]],
        capabilities=ModelCapabilities(reasoning_levels=[]),
    )
    loop = _loop(tmp_path, provider)
    await loop.run("重构多文件并跑 pytest")
    assert provider.efforts == [None]
    assert loop._effort_reason == ""


@pytest.mark.asyncio
async def test_loop_continuation_keeps_effort(tmp_path: Path) -> None:
    provider = MockProvider(
        rounds=[
            [ChatDelta(type="text", text="working"), ChatDelta(type="end")],
            [ChatDelta(type="text", text="done"), ChatDelta(type="end")],
        ]
    )
    loop = _loop(tmp_path, provider)
    await loop.run("重构 src/spark/core/loop.py 的并发执行，并跑 pytest 修复失败")
    await loop.run("继续")
    assert provider.efforts == ["high", "high"]
    assert loop._effort_reason == "continuation"


@pytest.mark.asyncio
async def test_loop_new_simple_task_downgrades(tmp_path: Path) -> None:
    provider = MockProvider(
        rounds=[
            [ChatDelta(type="text", text="working"), ChatDelta(type="end")],
            [ChatDelta(type="text", text="hi"), ChatDelta(type="end")],
        ]
    )
    loop = _loop(tmp_path, provider)
    await loop.run("重构 src/spark/core/loop.py 的并发执行，并跑 pytest 修复失败")
    await loop.run("你好")
    assert provider.efforts == ["high", "low"]
