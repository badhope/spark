from __future__ import annotations

import httpx
import pytest

from spark.providers.probe import discover_models, list_models


def _catalog() -> dict:
    return {
        "object": "list",
        "data": [
            {
                "id": "model-b",
                "name": "Model B",
                "owned_by": "gateway",
                "context_length": 131072,
                "max_output_tokens": 8192,
            },
            {
                "id": "model-a",
                "display_name": "Model A",
                "model_info": {"context_window": 32768, "max_tokens": 4096},
            },
        ],
    }


@pytest.mark.asyncio
async def test_discover_models_returns_ids_and_limits() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/v1/models"
        assert request.headers["authorization"] == "Bearer test-key"
        return httpx.Response(200, json=_catalog())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await discover_models(
            base_url="https://api.example.com/v1", api_key="test-key", client=client
        )

    assert result.ok
    assert [m.id for m in result.models] == ["model-a", "model-b"]
    assert result.models[0].context_length == 32768
    assert result.models[0].max_output_tokens == 4096
    assert result.models[1].context_length == 131072
    assert result.latency_ms >= 0


@pytest.mark.asyncio
async def test_discover_models_falls_back_to_v1_for_bare_host() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/models":
            return httpx.Response(404, text="missing")
        assert request.url.path == "/v1/models"
        return httpx.Response(200, json=_catalog())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await discover_models(
            base_url="https://api.example.com", api_key="test-key", client=client
        )

    assert result.ok
    assert len(result.models) == 2
    assert "v1/models" in result.details[0]


@pytest.mark.asyncio
async def test_discover_models_reports_html_instead_of_empty_list() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<!doctype html><title>console</title>")

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        result = await discover_models(
            base_url="https://api.example.com/v1", api_key="test-key", client=client
        )

    assert result.ok is False
    assert "non-JSON" in (result.error or "")


@pytest.mark.asyncio
async def test_list_models_compatibility_wrapper_filters_metadata() -> None:
    def handler(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json=_catalog())

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        ids = await list_models(
            base_url="https://api.example.com/v1", api_key="test-key", client=client
        )

    assert ids == ["model-a", "model-b"]
