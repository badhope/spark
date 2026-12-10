from __future__ import annotations

import json

import httpx
import pytest

from spark.providers.probe import auto_select_models


def _catalog(ids: list[str]) -> dict:
    return {"object": "list", "data": [{"id": model_id} for model_id in ids]}


@pytest.mark.asyncio
async def test_auto_select_skips_dead_free_model_and_returns_next() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/models":
            return httpx.Response(200, json=_catalog(["free-a", "free-b", "paid-a"]))
        assert request.url.path == "/v1/chat/completions"
        model = json.loads(request.content)["model"]
        if model == "free-a":
            return httpx.Response(404, json={"error": "not served"})
        if model == "free-b":
            return httpx.Response(
                200,
                json={"choices": [{"message": {"role": "assistant", "content": "OK"}}]},
            )
        return httpx.Response(500, json={"error": "should not be tried"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await auto_select_models(
            base_url="https://api.example.com/v1",
            api_key="test-key",
            max_candidates=4,
            client=client,
        )

    assert result.ok is True
    assert result.selected == "free-b"
    assert [c.id for c in result.candidates] == ["free-a", "free-b"]
    assert result.candidates[0].ok is False
    assert "HTTP 404" in (result.candidates[0].error or "")
    assert result.candidates[1].ok is True
    assert result.fallback_models == []


@pytest.mark.asyncio
async def test_auto_select_stops_on_429() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/models":
            return httpx.Response(200, json=_catalog(["free-rate-limited", "free-z"]))
        assert request.url.path == "/v1/chat/completions"
        model = json.loads(request.content)["model"]
        calls.append(model)
        return httpx.Response(429, text="rate limit")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await auto_select_models(
            base_url="https://api.example.com/v1",
            api_key="test-key",
            max_candidates=4,
            client=client,
        )

    assert result.ok is False
    assert calls == ["free-rate-limited"]
    assert len(result.candidates) == 1
    assert "HTTP 429" in (result.candidates[0].error or "")


@pytest.mark.asyncio
async def test_auto_select_never_silently_chooses_paid_model() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/models"
        return httpx.Response(200, json=_catalog(["paid-a", "paid-b"]))

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await auto_select_models(
            base_url="https://api.example.com/v1",
            api_key="test-key",
            client=client,
        )

    assert result.ok is False
    assert result.selected is None
    assert result.candidates == []
    assert "no free models" in (result.error or "")


@pytest.mark.asyncio
async def test_auto_select_accepts_reasoning_only_answer() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/models":
            return httpx.Response(200, json=_catalog(["free-reasoning"]))
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": None,
                            "reasoning_content": "I am alive",
                        }
                    }
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await auto_select_models(
            base_url="https://api.example.com/v1",
            api_key="test-key",
            client=client,
        )

    assert result.ok is True
    assert result.selected == "free-reasoning"


@pytest.mark.asyncio
async def test_auto_select_continues_after_single_model_quota_429() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/models":
            return httpx.Response(200, json=_catalog(["free-a-quota", "free-z-good"]))
        assert request.url.path == "/v1/chat/completions"
        model = json.loads(request.content)["model"]
        calls.append(model)
        if model == "free-a-quota":
            return httpx.Response(429, json={"error": {"type": "free_quota_exhausted"}})
        return httpx.Response(
            200,
            json={"choices": [{"message": {"role": "assistant", "content": "OK"}}]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await auto_select_models(
            base_url="https://api.example.com/v1",
            api_key="test-key",
            client=client,
        )

    assert result.ok is True
    assert result.selected == "free-z-good"
    assert calls == ["free-a-quota", "free-z-good"]


@pytest.mark.asyncio
async def test_full_pool_skips_quota_and_builds_multi_fallback_chain() -> None:
    calls: list[str] = []
    ids = ["aa-quota", "ab-quota", "chat-a", "chat-b", "chat-c", "embed-x"]
    good = {"chat-a", "chat-b", "chat-c"}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/models":
            return httpx.Response(200, json=_catalog(ids))
        assert request.url.path == "/v1/chat/completions"
        model = json.loads(request.content)["model"]
        calls.append(model)
        if model not in good:
            return httpx.Response(429, json={"error": {"type": "free_quota_exhausted"}})
        return httpx.Response(
            200, json={"choices": [{"message": {"role": "assistant", "content": "OK"}}]}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await auto_select_models(
            base_url="https://api.example.com/v1",
            api_key="test-key",
            max_candidates=6,
            include_all=True,
            max_fallbacks=2,
            client=client,
        )

    assert result.ok is True
    assert result.selected == "chat-a"
    assert result.fallback_models == ["chat-b", "chat-c"]
    assert sorted(calls) == sorted(["aa-quota", "ab-quota", "chat-a", "chat-b", "chat-c"]), calls
    assert len(calls) == len(set(calls))
    assert "embed-x" not in calls
    assert len(result.candidates) == 5


@pytest.mark.asyncio
async def test_full_pool_continues_past_plain_429() -> None:
    calls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/v1/models":
            return httpx.Response(200, json=_catalog(["m1", "m2"]))
        model = json.loads(request.content)["model"]
        calls.append(model)
        if model == "m1":
            return httpx.Response(429, text="rate limit")
        return httpx.Response(
            200, json={"choices": [{"message": {"role": "assistant", "content": "OK"}}]}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await auto_select_models(
            base_url="https://api.example.com/v1",
            api_key="test-key",
            include_all=True,
            client=client,
        )

    assert result.ok is True
    assert result.selected == "m2"
    assert calls == ["m1", "m2"]
