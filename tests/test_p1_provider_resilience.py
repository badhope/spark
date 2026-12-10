"""P1 新能力回归：usage 真实回填 / fallback 链 / 凭据池 / small_model。

不触网：litellm.acompletion 全部 monkeypatch 为脚本化假流。
"""
from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from spark.config import SparkConfig
from spark.models import ChatMessage
from spark.providers.openai_compat import OpenAICompatProvider


def _chunk(content: str | None = None, usage: dict | None = None) -> SimpleNamespace:
    delta = SimpleNamespace(content=content, tool_calls=None, reasoning_content=None)
    choice = SimpleNamespace(delta=delta)
    return SimpleNamespace(choices=[choice], usage=usage)


def _usage_chunk(prompt: int, completion: int, reasoning: int = 0) -> SimpleNamespace:
    details = SimpleNamespace(reasoning_tokens=reasoning) if reasoning else None
    return SimpleNamespace(
        choices=[],
        usage=SimpleNamespace(
            prompt_tokens=prompt,
            completion_tokens=completion,
            completion_tokens_details=details,
        ),
    )


class _FakeStream:
    def __init__(self, chunks: list[SimpleNamespace]) -> None:
        self._chunks = chunks

    def __aiter__(self):
        return self

    async def __anext__(self):
        if self._chunks:
            return self._chunks.pop(0)
        raise StopAsyncIteration


def _patch_litellm(monkeypatch: pytest.MonkeyPatch, responses: list[Any]) -> dict:
    """替换 litellm.acompletion；responses 元素为 chunk 列表或抛出的异常。"""
    calls: dict[str, Any] = {"kwargs": []}

    async def fake_acompletion(**kwargs):
        calls["kwargs"].append(kwargs)
        item = responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return _FakeStream(list(item))

    monkeypatch.setattr("litellm.acompletion", fake_acompletion)
    return calls


@pytest.mark.asyncio
async def test_stream_reports_usage_on_end_delta(monkeypatch):
    p = OpenAICompatProvider("https://x.example/v1", "m1", "k1", max_retries=0)
    calls = _patch_litellm(
        monkeypatch,
        [[_chunk("hi"), _usage_chunk(prompt=11, completion=7, reasoning=3)]],
    )
    deltas = [d async for d in p.stream([ChatMessage(role="user", content="q")], tools=[])]
    end = deltas[-1]
    assert end.type == "end"
    assert end.usage == {"prompt_tokens": 11, "completion_tokens": 7, "reasoning_tokens": 3}
    # usage 请求参数已下发
    assert calls["kwargs"][0]["stream_options"] == {"include_usage": True}


@pytest.mark.asyncio
async def test_fallback_chain_switches_model(monkeypatch):
    p = OpenAICompatProvider(
        "https://x.example/v1", "main-model", "k1",
        max_retries=0, fallback_models=["backup-model"],
    )
    calls = _patch_litellm(
        monkeypatch,
        [
            RuntimeError("boom: 500"),  # 主模型失败（不可重试路径→切 fallback）
            [_chunk("ok from backup")],
        ],
    )
    deltas = [d async for d in p.stream([ChatMessage(role="user", content="q")], tools=[])]
    texts = "".join(d.text or "" for d in deltas if d.type == "text")
    assert texts == "ok from backup"
    models = [kw["model"] for kw in calls["kwargs"]]
    assert models == ["main-model", "backup-model"]
    assert p.active_model == "backup-model"
    assert p.fallback_from == "main-model"


@pytest.mark.asyncio
async def test_all_targets_fail_raises_sanitized(monkeypatch):
    p = OpenAICompatProvider(
        "https://x.example/v1", "main-model", "secret-key-1",
        max_retries=0, fallback_models=["backup-model"],
    )
    _patch_litellm(
        monkeypatch,
        [RuntimeError("auth failed for secret-key-1"), RuntimeError("nope")],
    )
    with pytest.raises(RuntimeError) as ei:
        async for _ in p.stream([ChatMessage(role="user", content="q")], tools=[]):
            pass
    assert "secret-key-1" not in str(ei.value)
    assert "main-model, backup-model" in str(ei.value)


@pytest.mark.asyncio
async def test_credential_pool_rotates(monkeypatch):
    p = OpenAICompatProvider(
        "https://x.example/v1", "m", "k1", max_retries=1, api_keys=["k2"],
    )
    calls = _patch_litellm(
        monkeypatch,
        [
            TimeoutError("transient"),  # 可重试异常 → 下一次尝试轮换密钥
            [_chunk("ok")],
        ],
    )
    _ = [d async for d in p.stream([ChatMessage(role="user", content="q")], tools=[])]
    keys = [kw["api_key"] for kw in calls["kwargs"]]
    assert keys == ["k1", "k2"]  # 失败后轮换到池内下一把


@pytest.mark.asyncio
async def test_drops_reasoning_effort_after_400(monkeypatch):
    class _BadRequest(Exception):
        status_code = 400

    p = OpenAICompatProvider("https://x.example/v1", "m", "k", max_retries=0)
    calls = _patch_litellm(
        monkeypatch,
        [
            _BadRequest("invalid request"),  # gateway rejects reasoning_effort
            [_chunk("ok")],
        ],
    )
    deltas = [
        d
        async for d in p.stream(
            [ChatMessage(role="user", content="q")], tools=[], effort="medium"
        )
    ]
    texts = "".join(d.text or "" for d in deltas if d.type == "text")
    assert texts == "ok"
    assert calls["kwargs"][0]["reasoning_effort"] == "medium"
    assert "reasoning_effort" not in calls["kwargs"][1]


def test_small_model_config_and_compactor_routing(tmp_path):
    from spark.core.compact import Compactor
    from spark.providers.mock import MockProvider

    cfg = SparkConfig()
    cfg.provider.small_model = "cheap-model"
    c = Compactor(provider=MockProvider(), cfg=cfg)
    assert c._summary_model == "cheap-model"
    # 留空 = 主模型
    cfg2 = SparkConfig()
    c2 = Compactor(provider=MockProvider(), cfg=cfg2)
    assert c2._summary_model == cfg2.provider.model


def test_provider_config_fields():
    cfg = SparkConfig()
    assert cfg.provider.api_keys == []
    assert cfg.provider.fallback_models == []
    assert cfg.provider.small_model == ""
    cfg.provider.fallback_models = ["m2", "m2"]
    cfg.provider.api_keys = ["a", "a"]
    assert cfg.provider.fallback_models == ["m2", "m2"]  # 原样保存，去重在 provider 内部


@pytest.mark.asyncio
async def test_free_quota_429_skips_retry_backoff(monkeypatch):
    """免费额度耗尽要立刻切 fallback，不能在 inline edit 里白等 7 秒退避。"""
    import spark.providers.openai_compat as mod

    calls: list[str] = []

    class QuotaError(Exception):
        status_code = 429

    async def fake_completion(**kwargs):
        calls.append(str(kwargs.get("model")))
        raise QuotaError("该免费线路今日额度已用完")

    monkeypatch.setattr(mod, "_litellm", lambda: SimpleNamespace(acompletion=fake_completion))
    provider = OpenAICompatProvider("https://example.invalid/v1", "primary", "k", max_retries=3)
    response, error = await provider._request_with_retries(
        "primary", [ChatMessage(role="user", content="hi")], [], None
    )
    assert response is None and error is not None
    assert calls == ["primary"], "quota exhaustion must not be retried"


@pytest.mark.asyncio
async def test_plain_429_skips_retry_backoff(monkeypatch):
    """普通限流也应立刻换下一个模型，而不是 1+2+4 秒退避。"""
    import spark.providers.openai_compat as mod

    calls: list[str] = []

    class RateError(Exception):
        status_code = 429

    async def fake_completion(**kwargs):
        calls.append(str(kwargs.get("model")))
        raise RateError("rate limit reached")

    monkeypatch.setattr(mod, "_litellm", lambda: SimpleNamespace(acompletion=fake_completion))
    provider = OpenAICompatProvider(
        "https://example.invalid/v1", "primary", "k", max_retries=3,
        fallback_models=["backup"],
    )
    response, error = await provider._request_with_retries(
        "primary", [ChatMessage(role="user", content="hi")], [], None
    )
    assert response is None and error is not None
    assert calls == ["primary"], "plain 429 must not be retried on the same model"


@pytest.mark.asyncio
async def test_stalled_stream_switches_to_fallback(monkeypatch):
    """模型只回响应头、不吐 chunk 时，不能在 120s 请求超时里干等。"""
    import asyncio

    from spark.providers import openai_compat as mod

    calls: list[str] = []

    class Slow:
        def __aiter__(self):
            return self

        async def __anext__(self):
            await asyncio.sleep(10)
            raise StopAsyncIteration

        async def aclose(self):
            return None

    async def fake_completion(**kwargs):
        calls.append(str(kwargs.get("model")))
        if len(calls) == 1:
            return Slow()
        return _FakeStream([_chunk("ok from backup")])

    monkeypatch.setattr(mod, "_litellm", lambda: SimpleNamespace(acompletion=fake_completion))
    provider = OpenAICompatProvider(
        "https://x.example/v1",
        "main-model",
        "k",
        max_retries=0,
        fallback_models=["backup-model"],
        stream_stall_timeout=0.05,
    )
    deltas = [
        d
        async for d in provider.stream(
            [ChatMessage(role="user", content="q")], tools=[]
        )
    ]
    texts = "".join(d.text or "" for d in deltas if d.type == "text")
    assert texts == "ok from backup"
    assert calls == ["main-model", "backup-model"]
    assert provider.active_model == "backup-model"
    assert provider.fallback_from == "main-model"


@pytest.mark.asyncio
async def test_open_timeout_caps_primary_retries_with_fallback(monkeypatch):
    """开流卡住时只重试主模型一次就切后备，不再把 120s 超时乘三轮。"""
    import asyncio

    from spark.providers import openai_compat as mod

    calls: list[str] = []

    async def fake_completion(**kwargs):
        model = str(kwargs.get("model"))
        calls.append(model)
        if model == "main-model":
            await asyncio.sleep(10)
        return _FakeStream([_chunk("ok from backup")])

    monkeypatch.setattr(mod, "_litellm", lambda: SimpleNamespace(acompletion=fake_completion))
    provider = OpenAICompatProvider(
        "https://x.example/v1",
        "main-model",
        "k",
        max_retries=3,
        fallback_models=["backup-model"],
        stream_stall_timeout=0.05,
    )
    deltas = [
        d
        async for d in provider.stream(
            [ChatMessage(role="user", content="q")], tools=[]
        )
    ]
    texts = "".join(d.text or "" for d in deltas if d.type == "text")
    assert texts == "ok from backup"
    assert calls == ["main-model", "main-model", "backup-model"]
