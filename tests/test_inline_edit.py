
import asyncio

import pytest

from spark.inline_edit import generate_inline_edit, generate_inline_edit_resilient
from spark.models import ChatDelta
from spark.providers.mock import MockProvider


@pytest.mark.asyncio
async def test_inline_edit_strips_fence() -> None:
    provider = MockProvider(rounds=[[__import__("spark.models", fromlist=["ChatDelta"]).ChatDelta(type="text", text="```python\nreturn x + 1\n```"), __import__("spark.models", fromlist=["ChatDelta"]).ChatDelta(type="end")]])
    result = await generate_inline_edit(
        provider,
        {"mode": "edit", "path": "a.py", "language": "python", "selected": "return x", "instruction": "add one"},
    )
    assert result["ok"] is True
    assert result["text"] == "return x + 1"


@pytest.mark.asyncio
async def test_edit_prompt_carries_surrounding_context() -> None:
    from spark.models import ChatDelta

    class Capture:
        messages = []

        async def stream(self, messages, tools, *, effort="low"):
            self.messages = messages
            yield ChatDelta(type="text", text="return x + 1")
            yield ChatDelta(type="end")

    provider = Capture()
    result = await generate_inline_edit(
        provider,
        {
            "mode": "edit",
            "path": "a.py",
            "language": "python",
            "selected": "return x",
            "prefix": "def f(x):\n    ",
            "suffix": "\n\ndef g():\n    return 2",
            "instruction": "add one",
        },
    )
    assert result["text"] == "return x + 1"
    prompt = provider.messages[-1].content
    assert "def f(x)" in prompt and "def g()" in prompt
    assert "<before_selection>" in prompt and "<after_selection>" in prompt


@pytest.mark.asyncio
async def test_nes_empty_is_not_a_failure() -> None:
    provider = MockProvider(rounds=[[__import__("spark.models", fromlist=["ChatDelta"]).ChatDelta(type="end")]])
    result = await generate_inline_edit(provider, {"mode": "nes", "path": "a.py", "prefix": "x = 1", "suffix": ""})
    assert result["ok"] is True
    assert result["text"] == ""


def test_inline_edit_apply_requires_exact_selection(tmp_path) -> None:
    from types import SimpleNamespace

    from spark.config import SparkConfig
    from spark.sandbox import WorkdirSandbox
    from spark.web._handlers_workbench import handle_inline_edit_apply

    cfg = SparkConfig()
    cfg.agent.sandbox_mode = "workspace"
    target = tmp_path / "a.py"
    target.write_text("x = 1\ny = 2\n", encoding="utf-8")
    original_hash = __import__("hashlib").sha256(target.read_bytes()).hexdigest()
    state = SimpleNamespace(
        cfg=cfg,
        workdir=tmp_path,
        sandbox=WorkdirSandbox(tmp_path, cfg),
    )
    handler = SimpleNamespace(
        _is_loopback=lambda: True,
        server=SimpleNamespace(state=state),
        _json=lambda status, payload: handler.responses.append((status, payload)),
        responses=[],
    )
    handle_inline_edit_apply(
        handler,
        {"path": "a.py", "selected": "x = 1", "replacement": "x = 10"},
    )
    status, payload = handler.responses[-1]
    assert status == 200 and payload["changed"] is True
    assert target.read_text(encoding="utf-8") == "x = 10\ny = 2\n"

    handle_inline_edit_apply(
        handler,
        {
            "path": "a.py",
            "selected": "y = 2",
            "replacement": "y = 20",
            "base_sha256": original_hash,
        },
    )
    status, payload = handler.responses[-1]
    assert status == 409
    assert payload["stale"] is True


@pytest.mark.asyncio
async def test_inline_edit_extracts_code_from_reasoning_prose() -> None:
    """模型把思考写在正文时，只取围栏里的替换片段，不能把解释写进文件。"""
    from spark.models import ChatDelta

    class Chatty:
        async def stream(self, messages, tools, *, effort=None):
            yield ChatDelta(type="text", text="Let me think.\n```python\nreturn x + 1\n```\nDone.")
            yield ChatDelta(type="end")

    result = await generate_inline_edit(Chatty(), {"mode": "edit", "selected": "return x"})
    assert result["text"] == "return x + 1"


def test_inline_edit_warmup_returns_timing_without_writing(tmp_path) -> None:
    from types import SimpleNamespace

    from spark.config import SparkConfig
    from spark.sandbox import WorkdirSandbox
    from spark.web._handlers_workbench import handle_inline_edit_warmup

    cfg = SparkConfig()
    cfg.provider.name = "mock"
    state = SimpleNamespace(cfg=cfg, workdir=tmp_path, sandbox=WorkdirSandbox(tmp_path, cfg))
    handler = SimpleNamespace(
        server=SimpleNamespace(state=state),
        _json=lambda status, payload: handler.responses.append((status, payload)),
        responses=[],
    )
    handle_inline_edit_warmup(handler, {})
    status, payload = handler.responses[-1]
    assert status == 200
    assert payload["ok"] is True
    assert isinstance(payload["latency_ms"], (int, float))
    assert list(tmp_path.iterdir()) == []


@pytest.mark.asyncio
async def test_inline_edit_strips_echoed_selection_tag() -> None:
    from spark.models import ChatDelta

    class Capture:
        async def stream(self, messages, tools, *, effort="low"):
            yield ChatDelta(type="text", text="def add(a, b):\n    return a + b\n</selection>")
            yield ChatDelta(type="end")

    result = await generate_inline_edit(
        Capture(),
        {"mode": "edit", "path": "a.py", "language": "python", "selected": "def add(a,b): ...", "instruction": "fix"},
    )
    assert result["text"] == "def add(a, b):\n    return a + b"


@pytest.mark.asyncio
async def test_inline_edit_drops_leading_thinking_prose() -> None:
    from spark.models import ChatDelta

    class Capture:
        async def stream(self, messages, tools, *, effort="low"):
            yield ChatDelta(
                type="text",
                text=(
                    "Thinking Process:\n\n"
                    "1. Analyze the request.\n"
                    "2. Fix the operator.\n\n"
                    "def add(a, b):\n    return a + b"
                ),
            )
            yield ChatDelta(type="end")

    result = await generate_inline_edit(
        Capture(),
        {"mode": "edit", "path": "a.py", "language": "python", "selected": "def add(a,b): return a-b", "instruction": "fix"},
    )
    assert result["text"] == "def add(a, b):\n    return a + b"


@pytest.mark.asyncio
async def test_inline_edit_drops_inline_prose_before_code() -> None:
    from spark.models import ChatDelta

    class Capture:
        async def stream(self, messages, tools, *, effort="low"):
            yield ChatDelta(type="text", text="Simple fix: change subtraction to addition.def add(a, b):\n    return a + b")
            yield ChatDelta(type="end")

    result = await generate_inline_edit(
        Capture(),
        {"mode": "edit", "path": "a.py", "language": "python", "selected": "def add(a,b): return a-b", "instruction": "fix"},
    )
    assert result["text"] == "def add(a, b):\n    return a + b"


@pytest.mark.asyncio
async def test_inline_edit_does_not_treat_prose_function_as_code() -> None:
    from spark.models import ChatDelta

    class Capture:
        async def stream(self, messages, tools, *, effort="low"):
            yield ChatDelta(type="text", text="function to do addition. Output code only.def add(a, b):\n    return a + b")
            yield ChatDelta(type="end")

    result = await generate_inline_edit(
        Capture(),
        {"mode": "edit", "path": "a.py", "language": "python", "selected": "def add(a,b): return a-b", "instruction": "fix"},
    )
    assert result["text"] == "def add(a, b):\n    return a + b"


@pytest.mark.asyncio
async def test_inline_edit_flags_unchanged_selection() -> None:
    """模型原样回显选区时不能当成功，否则编辑器会显示一个假修改。"""
    from spark.models import ChatDelta

    class Echo:
        async def stream(self, messages, tools, *, effort=None):
            yield ChatDelta(type="text", text="return x")
            yield ChatDelta(type="end")

    result = await generate_inline_edit(Echo(), {"mode": "edit", "selected": "return x"})
    assert result["ok"] is False
    assert result["unchanged"] is True
    assert result["error"] == "model returned the selection unchanged"


@pytest.mark.asyncio
async def test_inline_edit_drops_prose_inside_fence() -> None:
    """围栏里先写一段解释再给代码时，也只取代码。"""
    from spark.models import ChatDelta

    class Chatty:
        async def stream(self, messages, tools, *, effort=None):
            yield ChatDelta(type="text", text="```python\nWe need to change it.def add(a,b):\n    return a+b\n```")
            yield ChatDelta(type="end")

    result = await generate_inline_edit(
        Chatty(), {"mode": "edit", "selected": "def add(a,b):\n    return a-b"}
    )
    assert result["text"] == "def add(a,b):\n    return a+b"


def test_inline_edit_keeps_last_code_after_prose_aside() -> None:
    from spark.inline_edit import _clean

    raw = (
        "def add(a,b): return a-b. We need replacement to return a+b. "
        "Preserve indentation. Output just code.def add(a,b):\n    return a+b"
    )
    assert _clean(raw) == "def add(a,b):\n    return a+b"


def test_inline_edit_drops_short_prose_prefix() -> None:
    from spark.inline_edit import _clean

    assert _clean("Simple edit: change a-b to a+bdef add(a,b):\n    return a+b") == (
        "def add(a,b):\n    return a+b"
    )


@pytest.mark.asyncio
async def test_inline_edit_times_out_instead_of_hanging() -> None:
    import asyncio

    class Slow:
        async def stream(self, messages, tools, *, effort=None):
            await asyncio.sleep(0.2)
            yield None

    result = await generate_inline_edit(
        Slow(), {"mode": "edit", "selected": "x"}, timeout_sec=0.01
    )
    assert result["ok"] is False
    assert "timed out" in result["error"]


@pytest.mark.asyncio
async def test_inline_edit_retries_once_after_timeout() -> None:
    """第一次超时后应自动重试，而不是把 12 秒尾部直接抛给编辑器。"""
    class SlowThenFast:
        def __init__(self) -> None:
            self.calls = 0

        async def stream(self, messages, tools, *, effort=None):
            self.calls += 1
            if self.calls == 1:
                await asyncio.sleep(0.2)
            yield ChatDelta(type="text", text="return a + b")

    provider = SlowThenFast()
    result = await generate_inline_edit_resilient(
        provider, {"mode": "edit", "selected": "return a - b"}, timeout_sec=0.05, attempts=2
    )
    assert result["ok"] is True
    assert result["text"] == "return a + b"
    assert result["attempts"] == 2
    assert provider.calls == 2
    assert result["latency_ms"] >= result["attempt_latency_ms"]
