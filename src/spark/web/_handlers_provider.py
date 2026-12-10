"""Provider diagnostics: connection test and model discovery.

Kept separate from settings persistence so the model-settings surface has a
single, small backend module for everything that talks to the upstream provider.
"""

from __future__ import annotations

import asyncio as _asyncio
import threading as _threading

from spark.config import require_api_key
from spark.errors import ConfigError
from spark.providers.probe import auto_select_models, discover_models, probe_provider
from spark.web._httpbase import HandlerBase
from spark.web._routing import _route_state
from spark.web.utils import _probe_target_allowed

_TEST_PROBE_SEMAPHORE = _threading.BoundedSemaphore(2)
_MAX_TEST_BASE_URL_CHARS = 2048
_MAX_TEST_MODEL_CHARS = 256
_MAX_TEST_API_KEY_CHARS = 4096
TEST_PROBE_TIMEOUT_SEC = 120
DISCOVERY_TIMEOUT_SEC = 30
AUTO_SELECT_TIMEOUT_SEC = 90


def _handle_discover_models(handler: HandlerBase, body: dict) -> None:
    """List models advertised by an OpenAI-compatible endpoint.

    Shares the test endpoint's credential rule: the stored key only travels to
    the configured origin, while a different endpoint needs its own explicit
    key. Listing is best-effort and returns the HTTP/JSON error instead of
    pretending an empty list means "no models".
    """
    state = _route_state(handler)
    base_url = str(body.get("base_url") or state.cfg.provider.base_url).strip()
    explicit_key = str(body.get("api_key") or "").strip()
    if not base_url:
        handler._json(400, {"ok": False, "error": "base_url is required"})
        return
    if len(base_url) > _MAX_TEST_BASE_URL_CHARS:
        handler._json(400, {"ok": False, "error": "base_url is too long"})
        return
    if len(explicit_key) > _MAX_TEST_API_KEY_CHARS:
        handler._json(400, {"ok": False, "error": "api_key is too long"})
        return
    if not _probe_target_allowed(base_url, state.cfg.provider.base_url) and not explicit_key:
        handler._json(
            400,
            {
                "ok": False,
                "needs_api_key": True,
                "error": (
                    "切换端点探测模型时请一并填入该端点的 API Key；"
                    "存储的密钥只会发往当前已配置的地址"
                ),
            },
        )
        return
    api_key = explicit_key or (state.cfg.provider.api_key or "")
    if not api_key:
        try:
            api_key = require_api_key(state.cfg) or ""
        except ConfigError as exc:
            handler._json(400, {"ok": False, "error": str(exc)})
            return
    if len(api_key) > _MAX_TEST_API_KEY_CHARS:
        handler._json(400, {"ok": False, "error": "api_key is too long"})
        return
    slots = getattr(state, "test_probe_semaphore", _TEST_PROBE_SEMAPHORE)
    if not slots.acquire(blocking=False):
        handler._json(429, {"ok": False, "error": "too many model discoveries; retry later"})
        return
    try:
        result = _asyncio.run(
            _asyncio.wait_for(
                discover_models(base_url=base_url, api_key=api_key),
                timeout=DISCOVERY_TIMEOUT_SEC,
            )
        )
    except _asyncio.TimeoutError:
        handler._json(504, {"ok": False, "error": "model discovery timed out"})
        return
    except Exception as exc:  # noqa: BLE001 - top-level diagnostic boundary
        handler._json(
            502,
            {"ok": False, "error": f"model discovery failed: {type(exc).__name__}"},
        )
        return
    finally:
        slots.release()
    handler._json(200, result.public_dict())


def _handle_test(handler: HandlerBase, body: dict) -> None:
    state = _route_state(handler)
    base_url = str(
        body.get("base_url") or state.cfg.provider.base_url
    ).strip()
    model = str(body.get("model") or state.cfg.provider.model).strip()
    explicit_key = str(body.get("api_key") or "").strip()
    if len(base_url) > _MAX_TEST_BASE_URL_CHARS:
        handler._json(400, {"error": "base_url is too long"})
        return
    if len(model) > _MAX_TEST_MODEL_CHARS:
        handler._json(400, {"error": "model is too long"})
        return
    if len(explicit_key) > _MAX_TEST_API_KEY_CHARS:
        handler._json(400, {"error": "api_key is too long"})
        return
    try:
        rounds = max(1, min(int(body.get("rounds", 2)), 3))
    except (TypeError, ValueError):
        rounds = 2
    stored_key = state.cfg.provider.api_key or ""
    # The stored credential may only travel to the endpoint it belongs to. When
    # the user is testing a *different* endpoint before saving it, they must
    # bring their own key — otherwise "Test connection" could exfiltrate the
    # saved key to any host the form names.
    if not _probe_target_allowed(base_url, state.cfg.provider.base_url) and not explicit_key:
        handler._json(
            400,
            {
                "error": (
                    "切换端点测试时请一并填入该端点的 API Key；"
                    "存储的密钥只会发往当前已配置的地址"
                ),
                "needs_api_key": True,
            },
        )
        return
    api_key = explicit_key or stored_key
    if not api_key:
        try:
            api_key = require_api_key(state.cfg) or ""
        except ConfigError as exc:
            handler._json(400, {"ok": False, "error": str(exc)})
            return
    if len(api_key) > _MAX_TEST_API_KEY_CHARS:
        handler._json(400, {"error": "api_key is too long"})
        return
    probe_slots = getattr(state, "test_probe_semaphore", _TEST_PROBE_SEMAPHORE)
    if not probe_slots.acquire(blocking=False):
        handler._json(429, {"error": "too many connection tests; retry later"})
        return
    try:
        result = _asyncio.run(
            _asyncio.wait_for(
                probe_provider(
                    base_url=base_url, api_key=api_key, model=model, rounds=rounds
                ),
                timeout=TEST_PROBE_TIMEOUT_SEC,
            )
        )
    except _asyncio.TimeoutError:
        handler._json(504, {"ok": False, "error": "connection test timed out"})
        return
    except Exception as exc:  # aqg: top-level boundary
        handler._json(
            502,
            {"ok": False, "error": f"connection test failed: {type(exc).__name__}"},
        )
        return
    finally:
        probe_slots.release()
    handler._json(200 if result.ok else 502, result.public_dict())


def _handle_auto_select_models(handler: HandlerBase, body: dict) -> None:
    """Discover free models and live-check them, returning a safe recommendation.

    This is intentionally a separate endpoint from discovery: discovery is
    cheap and runs on every endpoint edit, while auto-selection performs real
    chat round-trips and must only run when the user asks for it.
    """
    state = _route_state(handler)
    base_url = str(body.get("base_url") or state.cfg.provider.base_url).strip()
    explicit_key = str(body.get("api_key") or "").strip()
    if not base_url:
        handler._json(400, {"ok": False, "error": "base_url is required"})
        return
    if len(base_url) > _MAX_TEST_BASE_URL_CHARS:
        handler._json(400, {"ok": False, "error": "base_url is too long"})
        return
    if len(explicit_key) > _MAX_TEST_API_KEY_CHARS:
        handler._json(400, {"ok": False, "error": "api_key is too long"})
        return
    if not _probe_target_allowed(base_url, state.cfg.provider.base_url) and not explicit_key:
        handler._json(
            400,
            {
                "ok": False,
                "needs_api_key": True,
                "error": (
                    "切换端点探测模型时请一并填入该端点的 API Key；"
                    "存储的密钥只会发往当前已配置的地址"
                ),
            },
        )
        return
    api_key = explicit_key or (state.cfg.provider.api_key or "")
    if not api_key:
        try:
            api_key = require_api_key(state.cfg) or ""
        except ConfigError as exc:
            handler._json(400, {"ok": False, "error": str(exc)})
            return
    if len(api_key) > _MAX_TEST_API_KEY_CHARS:
        handler._json(400, {"ok": False, "error": "api_key is too long"})
        return
    include_all = bool(body.get("include_all", False))
    cap = 24 if include_all else 8
    try:
        max_candidates = max(1, min(int(body.get("max_candidates", 4)), cap))
    except (TypeError, ValueError):
        max_candidates = 4
    try:
        max_fallbacks = max(1, min(int(body.get("max_fallbacks", 4)), 8))
    except (TypeError, ValueError):
        max_fallbacks = 4
    slots = getattr(state, "test_probe_semaphore", _TEST_PROBE_SEMAPHORE)
    if not slots.acquire(blocking=False):
        handler._json(429, {"ok": False, "error": "too many model probes; retry later"})
        return
    try:
        result = _asyncio.run(
            _asyncio.wait_for(
                auto_select_models(
                    base_url=base_url,
                    api_key=api_key,
                    max_candidates=max_candidates,
                    include_all=include_all,
                    max_fallbacks=max_fallbacks,
                ),
                timeout=AUTO_SELECT_TIMEOUT_SEC,
            )
        )
    except _asyncio.TimeoutError:
        handler._json(504, {"ok": False, "error": "auto-select timed out"})
        return
    except Exception as exc:  # noqa: BLE001 - top-level diagnostic boundary
        handler._json(
            502,
            {"ok": False, "error": f"auto-select failed: {type(exc).__name__}"},
        )
        return
    finally:
        slots.release()
    handler._json(200, result.public_dict())


__all__ = ["_handle_auto_select_models", "_handle_discover_models", "_handle_test"]
