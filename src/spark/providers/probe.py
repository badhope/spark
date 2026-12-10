from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

logger = logging.getLogger(__name__)

# Rotation-pool ordering: probe models from families that are known to follow
# code-edit instructions before alphabetical long-tail aliases. This only
# changes probe order; every advertised chat model remains eligible.
_PREFERRED_EXACT = (
    "glm-5.1",
    "glm-5.2",
    "glm-5.3-flash",
    "deepseek-v4.1-flash",
    "kimi-k3",
    "qwen3.8-27b",
    "claude-haiku-5-5",
    "gpt-6.1-sol-eco",
    "gemini-3.8-flash",
    "agents-a1",
)
_PREFERRED_FAMILIES = (
    "glm", "deepseek", "kimi", "qwen", "claude", "gpt", "gemini", "agents",
)


def _rotation_rank(model_id: str) -> int:
    """Curated order from tool-call + inline-format smoke tests.

    Exact ids first (fast, instruction-following), then remaining models of the
    same families, then the alphabetically sorted long tail.
    """
    lowered = model_id.casefold()
    for index, preferred in enumerate(_PREFERRED_EXACT):
        if lowered == preferred:
            return index
    offset = len(_PREFERRED_EXACT)
    for index, family in enumerate(_PREFERRED_FAMILIES):
        if lowered.startswith(family):
            return offset + index
    return offset + len(_PREFERRED_FAMILIES)

# 设计定位：探活刻意使用裸 httpx 而非 LiteLLM——它要验证的是端点的
# **原始线上协议**（SSE 帧格式、finish_reason / [DONE]、非流式结构）。
# LiteLLM 的宽容解析会掩盖不兼容端点，使 ``spark test`` / 设置页"测试连接"
# 失去诊断价值。其余一次性辅助调用（摘要/标题/记忆）已收敛到
# :mod:`spark.providers.auxiliary`，本模块是唯一保留的直连实现。

PROBE_PROMPT = (
    "Reply with exactly the token SPARK_OK followed by one short sentence "
    "about local coding agents. Do not refuse."
)
MIN_CONTENT_CHARS = 8
#: Budget for the *answer*. Reasoning models (glm-5.x, DeepSeek-R1, …) spend
#: hundreds of tokens thinking before emitting content, so a small cap made
#: them look broken: finish_reason=length with an empty content field.
#: 1200 leaves room for the reasoning pass plus the answer.
PROBE_MAX_TOKENS = 1200


@dataclass
class ProbeResult:
    ok: bool
    model: str
    base_url: str
    content: str = ""
    stream_content: str = ""
    rounds: int = 0
    latency_ms: int = 0
    error: str | None = None
    details: list[str] = field(default_factory=list)

    def public_dict(self) -> dict:
        return {
            "ok": self.ok,
            "model": self.model,
            "base_url": self.base_url,
            "content": self.content,
            "stream_content": self.stream_content,
            "rounds": self.rounds,
            "latency_ms": self.latency_ms,
            "error": self.error,
            "details": self.details,
        }


def _headers(api_key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}


@dataclass(frozen=True)
class DiscoveredModel:
    """A model advertised by an OpenAI-compatible ``GET /models`` endpoint."""

    id: str
    name: str = ""
    owned_by: str = ""
    context_length: int | None = None
    max_output_tokens: int | None = None
    created: int | None = None

    def public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name or self.id,
            "owned_by": self.owned_by,
            "context_length": self.context_length,
            "max_output_tokens": self.max_output_tokens,
            "created": self.created,
        }


@dataclass
class ModelDiscoveryResult:
    ok: bool
    base_url: str
    models: list[DiscoveredModel] = field(default_factory=list)
    latency_ms: int = 0
    error: str | None = None
    details: list[str] = field(default_factory=list)

    def public_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "base_url": self.base_url,
            "models": [m.public_dict() for m in self.models],
            "latency_ms": self.latency_ms,
            "error": self.error,
            "details": self.details,
        }


@dataclass(frozen=True)
class AutoModelCandidate:
    """One advertised model and whether a cheap live request answered."""

    id: str
    ok: bool
    latency_ms: int = 0
    error: str | None = None

    def public_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "ok": self.ok,
            "latency_ms": self.latency_ms,
            "error": self.error,
        }


@dataclass
class AutoSelectResult:
    ok: bool
    base_url: str
    selected: str | None = None
    fallback_models: list[str] = field(default_factory=list)
    candidates: list[AutoModelCandidate] = field(default_factory=list)
    error: str | None = None

    def public_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "base_url": self.base_url,
            "selected": self.selected,
            "fallback_models": self.fallback_models,
            "candidates": [c.public_dict() for c in self.candidates],
            "error": self.error,
        }


def _positive_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    try:
        number = int(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def _first_positive_int(item: dict[str, Any], *keys: str) -> int | None:
    for key in keys:
        number = _positive_int(item.get(key))
        if number is not None:
            return number
    return None


def _discovered_model(item: dict[str, Any]) -> DiscoveredModel | None:
    model_id = item.get("id") or item.get("name")
    if not model_id:
        return None
    # Some gateways put limits under ``meta`` / ``model_info``; read both the
    # flat and nested forms without inventing values.
    meta: dict[str, Any] = dict(item["meta"]) if isinstance(item.get("meta"), dict) else {}
    info: dict[str, Any] = dict(item["model_info"]) if isinstance(item.get("model_info"), dict) else {}
    merged: dict[str, Any] = {**info, **meta, **item}
    return DiscoveredModel(
        id=str(model_id),
        name=str(item.get("display_name") or item.get("name") or model_id),
        owned_by=str(item.get("owned_by") or ""),
        context_length=_first_positive_int(
            merged,
            "context_length",
            "context_window",
            "max_context_length",
            "max_model_len",
        ),
        max_output_tokens=_first_positive_int(
            merged,
            "max_output_tokens",
            "max_tokens",
            "output_token_limit",
        ),
        created=_positive_int(item.get("created")),
    )


def _model_list_urls(base_url: str) -> list[str]:
    base = base_url.strip().rstrip("/")
    if base.endswith("/chat/completions"):
        base = base[: -len("/chat/completions")].rstrip("/")
    urls = [f"{base}/models"]
    # Bare hosts (OpenAI, DeepSeek, Ollama) usually expose the OpenAI-compatible
    # prefix under /v1. Try the direct path first because gateways such as
    # NewAPI/BigModel already include their API prefix in base_url.
    if not base.endswith("/v1"):
        urls.append(f"{base}/v1/models")
    return urls


async def discover_models(
    *, base_url: str, api_key: str, client: httpx.AsyncClient | None = None
) -> ModelDiscoveryResult:
    """List models from an OpenAI-compatible endpoint, with limits if exposed.

    This is intentionally best-effort and diagnostic: an HTML page, a 404 or a
    non-standard envelope is returned as ``ok=False`` with the HTTP detail,
    not silently treated as an empty catalog.
    """
    base = base_url.strip().rstrip("/")
    if not base:
        return ModelDiscoveryResult(ok=False, base_url=base, error="base_url is required")
    if not api_key.strip():
        return ModelDiscoveryResult(ok=False, base_url=base, error="api_key is required")
    timeout = httpx.Timeout(20.0, connect=10.0)
    own_client = client is None
    client = client or httpx.AsyncClient(timeout=timeout)
    started = time.monotonic()
    errors: list[str] = []
    try:
        for url in _model_list_urls(base):
            try:
                resp = await client.get(url, headers=_headers(api_key))
            except Exception as exc:  # noqa: BLE001 - diagnostic endpoint
                errors.append(f"{url}: {type(exc).__name__}")
                continue
            if resp.status_code != 200:
                errors.append(f"{url}: HTTP {resp.status_code}")
                continue
            try:
                payload = resp.json()
            except (ValueError, TypeError):
                errors.append(f"{url}: returned non-JSON (check the Base URL)")
                continue
            data = payload.get("data") if isinstance(payload, dict) else payload
            if not isinstance(data, list):
                errors.append(f"{url}: response has no model list")
                continue
            seen: set[str] = set()
            models = []
            for item in data:
                if not isinstance(item, dict):
                    continue
                model = _discovered_model(item)
                if model is None or model.id in seen:
                    continue
                seen.add(model.id)
                models.append(model)
            models.sort(key=lambda m: m.id.lower())
            latency_ms = int((time.monotonic() - started) * 1000)
            return ModelDiscoveryResult(
                ok=True,
                base_url=base,
                models=models,
                latency_ms=latency_ms,
                details=[f"{len(models)} models from {url}"],
            )
        latency_ms = int((time.monotonic() - started) * 1000)
        return ModelDiscoveryResult(
            ok=False,
            base_url=base,
            latency_ms=latency_ms,
            error="; ".join(errors) or "model list unavailable",
            details=errors,
        )
    finally:
        if own_client:
            await client.aclose()


def _extract_reasoning(payload: dict) -> str:
    """Return reasoning_content / reasoning from the first choice, if any."""
    choices = payload.get("choices") or []
    if not choices:
        return ""
    message = choices[0].get("message") or {}
    for key in ("reasoning_content", "reasoning"):
        value = message.get(key)
        if isinstance(value, str) and value:
            return value
    return ""


def _finish_reason(payload: dict) -> str:
    choices = payload.get("choices") or []
    return str((choices[0] if choices else {}).get("finish_reason") or "?")


def _content_parts(content: list) -> str:
    parts = []
    for item in content:
        if isinstance(item, dict) and item.get("type") in {None, "text"}:
            parts.append(str(item.get("text") or item.get("content") or ""))
        elif isinstance(item, str):
            parts.append(item)
    return "".join(parts)


def _reasoning_text(
    payload: dict, keys: tuple[str, ...] = ("reasoning_content", "reasoning", "thinking")
) -> str:
    for key in keys:
        value = payload.get(key)
        if isinstance(value, str) and value.strip():
            return value
    return ""


def _extract_message_content(payload: dict) -> str:
    choices = payload.get("choices") or []
    if not choices:
        return ""
    message = choices[0].get("message") or {}
    content = message.get("content")
    if isinstance(content, str) and content.strip():
        return content
    if isinstance(content, list):
        joined = _content_parts(content)
        if joined.strip():
            return joined
    # Reasoning models (DeepSeek-R1 family, Step, many domestic endpoints) put
    # the answer in `reasoning_content` and leave `content` null.
    reasoning = _reasoning_text(message)
    if reasoning:
        return reasoning
    delta = choices[0].get("delta") or {}
    delta_content = delta.get("content")
    if isinstance(delta_content, str) and delta_content.strip():
        return delta_content
    return _reasoning_text(delta, ("reasoning_content", "reasoning"))

def _chat_url(base_url: str) -> str:
    return f"{base_url.rstrip('/')}/chat/completions"


async def _complete_once(client: httpx.AsyncClient, url: str, api_key: str, model: str, prompt: str) -> str:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": False,
        "max_tokens": PROBE_MAX_TOKENS,
        "temperature": 0,
    }
    resp = await client.post(url, headers=_headers(api_key), json=body)
    if resp.status_code >= 400:
        raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:400]}")
    payload = resp.json()
    text = _extract_message_content(payload).strip()
    if len(text) < MIN_CONTENT_CHARS:
        # A reasoning model may put everything in reasoning_content when the
        # budget still runs out; that is a truncated answer, not a live one —
        # but a non-empty reasoning field proves the endpoint *works*.
        reasoning = _extract_reasoning(payload).strip()
        if len(reasoning) < MIN_CONTENT_CHARS:
            raise RuntimeError(
                "model returned empty content and empty reasoning "
                f"(finish_reason={_finish_reason(payload)})"
            )
        text = reasoning
    return text


async def _stream_once(client: httpx.AsyncClient, url: str, api_key: str, model: str, prompt: str) -> str:
    body = {
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "stream": True,
        "max_tokens": PROBE_MAX_TOKENS,
        "temperature": 0,
    }
    parts: list[str] = []
    finished = False
    async with client.stream("POST", url, headers=_headers(api_key), json=body) as resp:
        if resp.status_code >= 400:
            raw = (await resp.aread()).decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {resp.status_code}: {raw[:400]}")
        async for line in resp.aiter_lines():
            if not line or line.startswith(":"):
                continue
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                finished = True
                break
            try:
                chunk = json.loads(data)
            except json.JSONDecodeError:
                continue
            choice = (chunk.get("choices") or [{}])[0]
            delta = choice.get("delta") or {}
            content = delta.get("content")
            if isinstance(content, str) and content:
                parts.append(content)
            else:
                # Reasoning-only streams (same family as the non-stream path).
                for key in ("reasoning_content", "reasoning"):
                    value = delta.get(key)
                    if isinstance(value, str) and value:
                        parts.append(value)
                        break
            if choice.get("finish_reason"):
                finished = True
    text = "".join(parts).strip()
    if not finished:
        raise RuntimeError("stream ended without finish_reason or [DONE]")
    if len(text) < MIN_CONTENT_CHARS:
        raise RuntimeError("stream returned empty or too-short content")
    return text


async def probe_provider(
    *,
    base_url: str,
    api_key: str,
    model: str,
    rounds: int = 2,
    client: httpx.AsyncClient | None = None,
) -> ProbeResult:
    if not base_url.strip():
        return ProbeResult(ok=False, model=model, base_url=base_url, error="base_url is required")
    if not api_key.strip():
        return ProbeResult(ok=False, model=model, base_url=base_url, error="api_key is required")
    if not model.strip():
        return ProbeResult(ok=False, model=model, base_url=base_url, error="model is required")
    url = _chat_url(base_url)
    timeout = httpx.Timeout(connect=10.0, read=45.0, write=10.0, pool=10.0)
    started = time.monotonic()
    own_client = client is None
    client = client or httpx.AsyncClient(timeout=timeout)
    contents: list[str] = []
    streams: list[str] = []
    details: list[str] = []
    try:
        for i in range(max(rounds, 1)):
            complete = await _complete_once(client, url, api_key, model, PROBE_PROMPT)
            stream = await _stream_once(client, url, api_key, model, PROBE_PROMPT)
            contents.append(complete)
            streams.append(stream)
            details.append(f"round {i + 1}: complete={len(complete)} chars, stream={len(stream)} chars, finished=yes")
        latency_ms = int((time.monotonic() - started) * 1000)
        return ProbeResult(
            ok=True,
            model=model,
            base_url=base_url.rstrip("/"),
            content=contents[-1],
            stream_content=streams[-1],
            rounds=len(contents),
            latency_ms=latency_ms,
            details=details,
        )
    except Exception as exc:
        latency_ms = int((time.monotonic() - started) * 1000)
        return ProbeResult(
            ok=False,
            model=model,
            base_url=base_url.rstrip("/"),
            content=contents[-1] if contents else "",
            stream_content=streams[-1] if streams else "",
            rounds=len(contents),
            latency_ms=latency_ms,
            error=str(exc),
            details=details,
        )
    finally:
        if own_client:
            await client.aclose()


async def list_models(
    *, base_url: str, api_key: str, client: httpx.AsyncClient | None = None
) -> list[str]:
    """Return the model ids the endpoint advertises at ``GET /models``.

    Separate from :func:`probe_provider`: listing tells you what *exists* on the
    account, probing tells you what actually answers. Both are needed — several
    gateways list models they cannot serve. Kept as a thin compatibility
    wrapper for CLI commands; the settings page uses :func:`discover_models`
    for metadata and error details.
    """
    if not base_url.strip() or not api_key.strip():
        return []
    result = await discover_models(base_url=base_url, api_key=api_key, client=client)
    return [model.id for model in result.models] if result.ok else []


async def _quick_model_check(
    client: httpx.AsyncClient,
    *,
    url: str,
    api_key: str,
    model: str,
    timeout_sec: float = 12.0,
) -> tuple[bool, str | None]:
    """Cheap liveness check used by auto-selection.

    This deliberately does *not* score quality or run the full two-round probe:
    it only answers “does this advertised model respond at all?”.  A 200 that
    contains either visible content or reasoning is treated as alive; a 429 is
    surfaced to the caller so it can stop instead of hammering the gateway.
    """
    body = {
        "model": model,
        "messages": [{"role": "user", "content": "Reply with exactly: OK"}],
        "stream": False,
        "max_tokens": 64,
        "temperature": 0,
    }
    try:
        resp = await client.post(url, headers=_headers(api_key), json=body, timeout=timeout_sec)
    except Exception as exc:  # noqa: BLE001 - diagnostic boundary
        return False, f"{type(exc).__name__}: {str(exc)[:160]}"
    if resp.status_code >= 400:
        return False, f"HTTP {resp.status_code}: {resp.text[:160]}"
    try:
        payload = resp.json()
    except (ValueError, TypeError):
        return False, "non-JSON response"
    choices = payload.get("choices") if isinstance(payload, dict) else None
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        return False, "response has no choices"
    message = choices[0].get("message") if isinstance(choices[0].get("message"), dict) else {}
    content = message.get("content") if isinstance(message.get("content"), str) else ""
    reasoning = ""
    for key in ("reasoning_content", "reasoning"):
        value = message.get(key)
        if isinstance(value, str) and value:
            reasoning = value
            break
    if not content.strip() and not reasoning.strip():
        return False, "empty answer (no content or reasoning)"
    return True, None


async def auto_select_models(
    *,
    base_url: str,
    api_key: str,
    max_candidates: int = 4,
    include_all: bool = False,
    max_fallbacks: int = 2,
    client: httpx.AsyncClient | None = None,
) -> AutoSelectResult:
    """Discover models, then return the first one that actually answers.

    Default mode only considers ids containing ``free`` (case-insensitive), and
    a 429 stops the scan so ordinary auto-detection cannot amplify a rate limit.
    ``include_all=True`` is the explicit rotation-pool mode: it probes every
    chat-capable advertised model in small parallel batches, skips quota/rate
    limited models, and returns up to ``max_fallbacks`` healthy backups.
    """
    base = base_url.strip().rstrip("/")
    if not base:
        return AutoSelectResult(ok=False, base_url=base, error="base_url is required")
    if not api_key.strip():
        return AutoSelectResult(ok=False, base_url=base, error="api_key is required")
    own_client = client is None
    client = client or httpx.AsyncClient(timeout=httpx.Timeout(20.0, connect=10.0))
    try:
        discovery = await discover_models(base_url=base, api_key=api_key, client=client)
        if not discovery.ok:
            return AutoSelectResult(
                ok=False,
                base_url=base,
                error=discovery.error or "model discovery failed",
            )
        free_ids = [
            m.id for m in discovery.models if "free" in m.id.casefold()
        ]
        if include_all:
            # The gateway may advertise 100+ models, including embeddings,
            # speech and image endpoints that cannot answer chat. Skip the
            # obvious non-chat ids, then probe in small parallel batches so a
            # scan does not spend `candidates * 12s` before the user sees a
            # result. Quota-exhausted models are skipped, not treated as a
            # gateway-wide stop: the next model may still have quota.
            skip = (
                "embed", "rerank", "whisper", "tts", "speech",
                "dall", "image", "moderation", "ocr", "audio",
            )
            all_ids = [
                m.id for m in discovery.models
                if not any(token in m.id.casefold() for token in skip)
            ]
            # Probe preferred code-model families first; dedupe before sorting
            # so a duplicate alias cannot consume a candidate slot twice.
            all_ids = sorted(
                dict.fromkeys(all_ids),
                key=lambda model: (_rotation_rank(model), model.casefold()),
            )
            candidates = all_ids[: max(1, min(max_candidates, 24))]
            if not candidates:
                return AutoSelectResult(
                    ok=False,
                    base_url=base,
                    error="endpoint advertises no chat models",
                )
            results: list[AutoModelCandidate] = []
            selected: str | None = None
            fallbacks: list[str] = []
            wanted_fallbacks = max(1, min(max_fallbacks, 8))

            async def _checked(model: str) -> tuple[bool, str | None, int]:
                started = time.monotonic()
                ok, error = await _quick_model_check(
                    client,
                    url=_chat_url(base),
                    api_key=api_key,
                    model=model,
                    timeout_sec=8.0,
                )
                return ok, error, int((time.monotonic() - started) * 1000)

            for start in range(0, len(candidates), 6):
                batch = candidates[start:start + 6]
                checked = await asyncio.gather(
                    *[_checked(model) for model in batch]
                )
                for model, (ok, error, latency_ms) in zip(batch, checked):
                    results.append(
                        AutoModelCandidate(
                            id=model,
                            ok=ok,
                            latency_ms=latency_ms,
                            error=error,
                        )
                    )
                    if ok:
                        if selected is None:
                            selected = model
                        elif len(fallbacks) < wanted_fallbacks:
                            fallbacks.append(model)
                if selected is not None and len(fallbacks) >= wanted_fallbacks:
                    break
            return AutoSelectResult(
                ok=selected is not None,
                base_url=base,
                selected=selected,
                fallback_models=fallbacks,
                candidates=results,
                error=None if selected else "no advertised model answered",
            )
        if not free_ids:
            return AutoSelectResult(
                ok=False,
                base_url=base,
                error="endpoint advertises no free models",
            )
        candidates = list(dict.fromkeys(free_ids))[: max(1, min(max_candidates, 8))]
        results: list[AutoModelCandidate] = []
        selected: str | None = None
        fallbacks: list[str] = []
        for model in candidates:
            started = time.monotonic()
            ok, error = await _quick_model_check(
                client, url=_chat_url(base), api_key=api_key, model=model
            )
            latency_ms = int((time.monotonic() - started) * 1000)
            results.append(
                AutoModelCandidate(id=model, ok=ok, latency_ms=latency_ms, error=error)
            )
            if ok:
                if selected is None:
                    selected = model
                elif len(fallbacks) < 2:
                    fallbacks.append(model)
            # A bare 429 means the gateway is rate-limiting us; continuing would
            # only create more 429s.  Some gateways instead return 429 when a
            # *specific* free model's daily quota is exhausted; in that case the
            # next model may still be usable, so keep scanning.
            if error and "HTTP 429" in error:
                quota_exhausted = (
                    "free_quota_exhausted" in error
                    or "额度已用完" in error
                    or "quota exhausted" in error.casefold()
                )
                if not quota_exhausted:
                    break
        return AutoSelectResult(
            ok=selected is not None,
            base_url=base,
            selected=selected,
            fallback_models=fallbacks,
            candidates=results,
            error=None if selected else "no advertised free model answered",
        )
    finally:
        if own_client:
            await client.aclose()
