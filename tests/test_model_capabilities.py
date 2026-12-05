"""M1 模型能力契约回归：推理归一化、工具裁剪、结构化路由、档案衔接。"""
from __future__ import annotations

from types import SimpleNamespace

import instructor
import pytest
from pydantic import ValidationError

from spark.capabilities import ModelCapabilities, effective_context_limit, infer_capabilities
from spark.config import ModelProfile, SparkConfig, activate_model_profile
from spark.providers.openai_compat import OpenAICompatProvider
from spark.structured import StructuredOutputError, mode_for_capabilities
from spark.structured import complete as structured_complete
from spark.web._handlers_models import _parse_capabilities


def test_infer_is_conservative_for_unknown_and_explicit_for_reasoning_models():
    assert infer_capabilities("openai_compat", "bailu-2.7-free").reasoning_levels == []
    assert infer_capabilities("openai_compat", "gpt-5.1").reasoning_levels == [
        "low",
        "medium",
        "high",
    ]
    local = infer_capabilities("llama_cpp", "qwen3-1b")
    assert local.reasoning_levels == [] and local.native_tools is False
    assert infer_capabilities("mock", "mock").native_tools is True


def test_reasoning_resolution_clamps_to_model_support():
    caps = ModelCapabilities(reasoning_levels=["low"], default_reasoning="low")
    assert caps.resolve_reasoning("high") == "low"
    assert caps.resolve_reasoning(None) == "low"
    caps_high = ModelCapabilities(reasoning_levels=["medium", "high"], default_reasoning="high")
    assert caps_high.resolve_reasoning("low") == "high"
    assert ModelCapabilities(reasoning_levels=[]).resolve_reasoning("high") is None


def test_capabilities_reject_unknown_level():
    with pytest.raises(ValidationError):
        ModelCapabilities(reasoning_levels=["ultra"])


def test_profile_activation_copies_capabilities_and_context_window():
    cfg = SparkConfig()
    profile = ModelProfile(
        id="p1",
        provider="openai_compat",
        base_url="https://x.example/v1",
        model="gpt-5",
        capabilities={"context_window": 65536},
    )
    activate_model_profile(cfg, profile)
    assert cfg.provider.capabilities.context_window == 65536
    assert cfg.effective_context_tokens == 65536
    assert effective_context_limit(cfg) == 65536


def test_profile_capabilities_are_explicit_preserved_or_reinferred():
    explicit, err = _parse_capabilities(
        {"capabilities": {"reasoning_levels": ["high"], "default_reasoning": "high"}},
        "openai_compat",
        "bailu-2.7-free",
    )
    assert err is None and explicit.reasoning_levels == ["high"]

    existing = ModelProfile(
        provider="openai_compat", model="bailu-2.7-free",
        capabilities={"reasoning_levels": [], "native_tools": False},
    )
    same, err = _parse_capabilities({}, "openai_compat", "bailu-2.7-free", existing)
    assert err is None and same.native_tools is False

    changed, err = _parse_capabilities({}, "openai_compat", "gpt-5", existing)
    assert err is None and changed.reasoning_levels == ["low", "medium", "high"]

    _, err = _parse_capabilities({"capabilities": {"reasoning_levels": ["ultra"]}}, "openai_compat", "m")
    assert err and "invalid capabilities" in err


def _provider(caps: ModelCapabilities, model: str = "m1") -> OpenAICompatProvider:
    return OpenAICompatProvider(
        "https://x.example/v1", model, "k", max_retries=0, capabilities=caps
    )


def _patch_acompletion(monkeypatch):
    calls: list[dict] = []

    async def fake(**kwargs):
        calls.append(kwargs)

        class _Stream:
            def __aiter__(self):
                return self

            async def __anext__(self):
                raise StopAsyncIteration

        return _Stream()

    monkeypatch.setattr("litellm.acompletion", fake)
    return calls


@pytest.mark.asyncio
async def test_provider_clamps_effort_and_omits_unsupported(monkeypatch):
    calls = _patch_acompletion(monkeypatch)
    p = _provider(ModelCapabilities(reasoning_levels=["low"], default_reasoning="low"))
    [d async for d in p.stream([], tools=[], effort="high")]
    assert calls[0]["reasoning_effort"] == "low"

    calls.clear()
    off = _provider(ModelCapabilities(reasoning_levels=[]))
    [d async for d in off.stream([], tools=[], effort="high")]
    assert "reasoning_effort" not in calls[0]


@pytest.mark.asyncio
async def test_provider_drops_native_tools_when_capability_says_no(monkeypatch):
    calls = _patch_acompletion(monkeypatch)
    p = _provider(ModelCapabilities(native_tools=False))
    tool = {"type": "function", "function": {"name": "read_file", "parameters": {}}}
    [d async for d in p.stream([], tools=[tool], effort="medium")]
    assert calls[0]["tools"] is None


@pytest.mark.asyncio
async def test_provider_routes_deepseek_budget_from_supported_level(monkeypatch):
    calls = _patch_acompletion(monkeypatch)
    p = _provider(ModelCapabilities(reasoning_levels=["high"], default_reasoning="high"), "deepseek-reasoner")
    [d async for d in p.stream([], tools=[], effort="low")]
    assert calls[0]["reasoning_effort"] == "high"
    assert calls[0]["extra_body"]["thinking"]["budget_tokens"] == 8192


def test_structured_mode_routes_by_capability():
    assert mode_for_capabilities(None) is instructor.Mode.JSON
    assert mode_for_capabilities(ModelCapabilities(structured_output="json")) is instructor.Mode.JSON
    assert mode_for_capabilities(ModelCapabilities(structured_output="tool")) is instructor.Mode.TOOLS
    assert (
        mode_for_capabilities(ModelCapabilities(structured_output="json_schema"))
        is instructor.Mode.JSON_SCHEMA
    )
    with pytest.raises(StructuredOutputError):
        mode_for_capabilities(ModelCapabilities(structured_output="none"))


@pytest.mark.asyncio
async def test_structured_disabled_capability_fails_before_network(monkeypatch):
    called = False

    async def fake(**_kwargs):
        nonlocal called
        called = True
        return SimpleNamespace()

    monkeypatch.setattr("litellm.acompletion", fake)
    from pydantic import BaseModel

    class _Out(BaseModel):
        value: str

    with pytest.raises(StructuredOutputError):
        await structured_complete(
            _Out,
            system="s",
            user="u",
            model="m",
            base_url="https://x.example/v1",
            api_key="k",
            capabilities=ModelCapabilities(structured_output="none"),
        )
    assert called is False
