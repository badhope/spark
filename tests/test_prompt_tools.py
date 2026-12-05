"""M3 prompt-tool protocol: render, history conversion, parse, provider fallback."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from spark.capabilities import ModelCapabilities
from spark.models import ChatMessage, ToolCall
from spark.providers import prompt_tools
from spark.providers.openai_compat import OpenAICompatProvider

TOOL = {
    "type": "function",
    "function": {
        "name": "read_file",
        "description": "Read a file",
        "parameters": {"type": "object", "properties": {"path": {"type": "string"}}},
    },
}


def test_render_and_history_are_text_only() -> None:
    messages = [
        ChatMessage(role="system", content="base"),
        ChatMessage(
            role="assistant",
            content="looking",
            tool_calls=[ToolCall(id="c1", name="read_file", arguments={"path": "a.py"})],
        ),
        ChatMessage(role="tool", name="read_file", tool_call_id="c1", content='{"ok":1}'),
    ]
    converted = prompt_tools.to_messages(messages, [TOOL])
    assert converted[0].role == "system" and "# Tools" in (converted[0].content or "")
    assert converted[1].role == "assistant" and "looking" in (converted[1].content or "")
    assert '<tool_call>{"name": "read_file"' in (converted[1].content or "")
    assert converted[2].role == "user" and "<tool_response>" in (converted[2].content or "")


def test_parse_strips_calls_and_filters_unknown() -> None:
    text = (
        "先看一下。"
        + prompt_tools.TOOL_OPEN
        + '{"name":"read_file","arguments":{"path":"a.py"}}'
        + prompt_tools.TOOL_CLOSE
        + prompt_tools.TOOL_OPEN
        + '{"name":"hallucinated","arguments":{}}'
        + prompt_tools.TOOL_CLOSE
    )
    calls, clean = prompt_tools.parse(text)
    assert [c.name for c in calls] == ["read_file", "hallucinated"]
    assert clean == "先看一下。"
    assert [c.name for c in prompt_tools.allowed(calls, [TOOL])] == ["read_file"]
    assert calls[0].arguments == {"path": "a.py"}


def _chunk(content: str | None) -> SimpleNamespace:
    delta = SimpleNamespace(content=content, tool_calls=None, reasoning_content=None)
    return SimpleNamespace(choices=[SimpleNamespace(delta=delta)], usage=None)


class _FakeStream:
    def __init__(self, chunks: list[SimpleNamespace]) -> None:
        self._chunks = chunks

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._chunks:
            return self._chunks.pop(0)
        raise StopAsyncIteration


@pytest.mark.asyncio
async def test_provider_prompt_fallback_parses_tool_call(monkeypatch):
    calls: list[dict] = []

    async def fake_acompletion(**kwargs):
        calls.append(kwargs)
        return _FakeStream(
            [
                _chunk("先看一下。"),
                _chunk(
                    prompt_tools.TOOL_OPEN
                    + '{"name":"read_file","arguments":{"path":"a.py"}}'
                    + prompt_tools.TOOL_CLOSE
                ),
            ]
        )

    monkeypatch.setattr("litellm.acompletion", fake_acompletion)
    p = OpenAICompatProvider(
        "https://x.example/v1",
        "text-only",
        "k",
        max_retries=0,
        capabilities=ModelCapabilities(native_tools=False, reasoning_levels=[]),
    )
    deltas = [d async for d in p.stream([ChatMessage(role="user", content="read")], [TOOL])]
    assert calls[0]["tools"] is None
    assert "# Tools" in calls[0]["messages"][0]["content"]
    assert "".join(d.text or "" for d in deltas if d.type == "text") == "先看一下。"
    tool_calls = [d.tool_call for d in deltas if d.type == "tool_call"]
    assert tool_calls and tool_calls[0].name == "read_file"
    assert tool_calls[0].arguments == {"path": "a.py"}
    assert deltas[-1].type == "end"


@pytest.mark.asyncio
async def test_text_only_provider_converts_tool_history_without_tools(monkeypatch):
    calls: list[dict] = []

    async def fake_acompletion(**kwargs):
        calls.append(kwargs)
        return _FakeStream([_chunk("done")])

    monkeypatch.setattr("litellm.acompletion", fake_acompletion)
    p = OpenAICompatProvider(
        "https://x.example/v1",
        "text-only",
        "k",
        max_retries=0,
        capabilities=ModelCapabilities(native_tools=False, reasoning_levels=[]),
    )
    history = [
        ChatMessage(role="user", content="read"),
        ChatMessage(
            role="assistant",
            content="",
            tool_calls=[ToolCall(id="c1", name="read_file", arguments={"path": "a.py"})],
        ),
        ChatMessage(role="tool", name="read_file", tool_call_id="c1", content='{"ok":1}'),
    ]
    deltas = [d async for d in p.stream(history, [])]
    assert calls[0]["tools"] is None
    assert calls[0]["messages"][1]["role"] == "assistant"
    assert calls[0]["messages"][2]["role"] == "user"
    assert "<tool_response>" in calls[0]["messages"][2]["content"]
    assert "".join(d.text or "" for d in deltas if d.type == "text") == "done"
