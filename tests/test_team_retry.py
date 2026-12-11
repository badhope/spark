from __future__ import annotations

from pathlib import Path

import pytest

from spark.config import SparkConfig
from spark.core.loop import AgentLoop
from spark.models import ChatDelta, TurnEvent
from spark.sandbox import WorkdirSandbox
from spark.store import SessionStore
from spark.tools.registry import ToolContext, ToolRegistry


class _TextProvider:
    def __init__(self, text: str = "parent-ok") -> None:
        self.text = text
        self.calls = 0

    async def stream(self, messages, tools):  # noqa: ANN001
        self.calls += 1
        yield ChatDelta(type="text", text=self.text)
        yield ChatDelta(type="end")


class _RejectingProvider:
    async def stream(self, messages, tools):  # noqa: ANN001
        raise RuntimeError("model not found: tiny-model")
        yield ChatDelta(type="end")


def _loop(tmp_path: Path, provider) -> tuple[AgentLoop, SessionStore]:
    cfg = SparkConfig()
    cfg.provider.name = "mock"
    cfg.provider.model = "parent-model"
    cfg.agent.approval = "full-auto"
    ctx = ToolContext(sandbox=WorkdirSandbox(tmp_path), config=cfg)
    store = SessionStore(tmp_path / "retry.db")
    sid = store.create_session(tmp_path, "parent-model", title="t")
    loop = AgentLoop(
        workdir=tmp_path,
        cfg=cfg,
        provider=provider,
        registry=ToolRegistry(ctx),
        store=store,
        session_id=sid,
    )
    return loop, store


def test_retry_plan_falls_back_only_before_tools() -> None:
    event = TurnEvent(
        type="turn_error",
        text="模型不存在或无权访问",
        data={"error": {"code": "model_not_found", "retryable": False}},
    )
    retry, model, reason = AgentLoop._child_retry_plan(event, "tiny-model", False)
    assert retry is True
    assert model == ""
    assert "parent model" in reason
    retry, model, _reason = AgentLoop._child_retry_plan(event, "tiny-model", True)
    assert retry is False
    assert model == "tiny-model"


@pytest.mark.asyncio
async def test_spawn_subtask_retries_declared_model_on_parent(tmp_path: Path, monkeypatch) -> None:
    import spark.providers.factory as factory

    parent = _TextProvider("parent-ok")
    loop, store = _loop(tmp_path, parent)

    def fake_create(_cfg):
        return _RejectingProvider()

    monkeypatch.setattr(factory, "create_provider", fake_create)

    events = [event async for event in loop.spawn_subtask("hi", model="tiny-model")]
    assert any(event.type == "subtask_retry" for event in events)
    retry = next(event for event in events if event.type == "subtask_retry")
    assert retry.data["from_model"] == "tiny-model"
    assert retry.data["to_model"] == ""
    assert any(event.type == "turn_end" and "parent-ok" in (event.text or "") for event in events)
    assert parent.calls == 1
    store.close()
