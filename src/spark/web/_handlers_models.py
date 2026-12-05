"""模型档案 CRUD + 一键切换（/api/models/save|delete|activate）。

从单文件 ``_handlers.py`` 按域拆出，行为不变；导入路径经
``spark.web._handlers`` facade 保持稳定。
"""

from __future__ import annotations

import asyncio as _asyncio
import os
import threading as _threading
import uuid
from typing import cast

from pydantic import ValidationError

from spark.capabilities import ModelCapabilities, infer_capabilities
from spark.config import PROVIDER_NAMES, ProviderName, activate_model_profile
from spark.errors import SparkError
from spark.providers.probe import probe_provider
from spark.web._handlers_common import _save_config
from spark.web._httpbase import HandlerBase
from spark.web._routing import _route_state

_PROFILE_TEST_TIMEOUT_SEC = 60
_PROFILE_TEST_SEMAPHORE = _threading.BoundedSemaphore(2)
_TESTABLE_PROVIDERS = {"openai_compat", "ollama"}


def _parse_resilience(body: dict) -> tuple[list[str], list[str], str]:
    """供应商韧性字段（可缺省）：api_keys 凭据池 / fallback_models 回退链 / small_model。"""
    raw_keys = body.get("api_keys")
    api_keys = [str(x).strip() for x in raw_keys if str(x).strip()] if isinstance(raw_keys, list) else []
    raw_fb = body.get("fallback_models")
    fallback_models = [str(x).strip() for x in raw_fb if str(x).strip()] if isinstance(raw_fb, list) else []
    small_model = str(body.get("small_model") or "").strip()
    return api_keys, fallback_models, small_model


def _parse_capabilities(
    body: dict, provider: str, model: str, existing=None
) -> tuple[ModelCapabilities, str | None]:
    """Explicit capabilities win; otherwise infer, preserving a same-target profile."""
    raw = body.get("capabilities")
    if raw is None:
        if existing is not None and existing.provider == provider and existing.model == model:
            return existing.capabilities, None
        return infer_capabilities(provider, model), None
    if not isinstance(raw, dict):
        return ModelCapabilities(), "capabilities must be an object"
    try:
        return ModelCapabilities.model_validate(raw), None
    except ValidationError as exc:
        return ModelCapabilities(), f"invalid capabilities: {exc.errors()[0].get('msg', '')}"


def _handle_models_save(handler: HandlerBase, body: dict) -> None:
    with _route_state(handler).settings_lock:
        _handle_models_save_locked(handler, body)


def _parse_model_request(body: dict) -> tuple[dict[str, str], str | None]:
    """Validate identity fields shared by create and update."""
    name = str(body.get("name") or "").strip()
    base_url = str(body.get("base_url") or "").strip()
    model = str(body.get("model") or "").strip()
    provider_name = str(body.get("provider") or "openai_compat").strip()
    api_key = str(body.get("api_key") or "").strip()
    if provider_name not in PROVIDER_NAMES:
        return {}, f"provider must be one of: {', '.join(PROVIDER_NAMES)}"
    native_without_base = provider_name in {"anthropic", "openai", "gemini", "bedrock"}
    if not model or (not base_url and not native_without_base):
        return {}, (
            "base_url and model are required "
            "(native Anthropic/OpenAI/Gemini/Bedrock omit base_url)"
        )
    return {
        "name": name,
        "base_url": base_url,
        "model": model,
        "provider_name": provider_name,
        "api_key": api_key,
        "id": str(body.get("id") or "").strip(),
    }, None


def _update_model_profile(
    existing,
    body: dict,
    request: dict[str, str],
    api_keys: list[str],
    fallback_models: list[str],
    small_model: str,
    capabilities: ModelCapabilities,
) -> None:
    provider_name = request["provider_name"]
    base_url = request["base_url"]
    same_target = (
        existing.provider == provider_name
        and existing.base_url.rstrip("/") == base_url.rstrip("/")
    )
    existing.name = request["name"] or existing.name or existing.model
    existing.provider = cast(ProviderName, provider_name)
    existing.base_url = base_url
    existing.model = request["model"]
    if request["api_key"] or not same_target:
        existing.api_key = request["api_key"]
    if "api_key_env" in body or not same_target:
        existing.api_key_env = str(body.get("api_key_env") or "").strip()
    if "api_keys" in body or not same_target:
        existing.api_keys = api_keys
    if "fallback_models" in body:
        existing.fallback_models = fallback_models
    if "small_model" in body:
        existing.small_model = small_model
    existing.capabilities = capabilities.model_copy(deep=True)


def _new_model_profile(
    state,
    body: dict,
    request: dict[str, str],
    api_keys: list[str],
    fallback_models: list[str],
    small_model: str,
    capabilities: ModelCapabilities,
):
    from spark.config import ModelProfile

    api_key = request["api_key"]
    provider_name = request["provider_name"]
    base_url = request["base_url"]
    if (
        not api_key
        and not state.cfg.active_profile_id
        and state.cfg.provider.name == provider_name
        and state.cfg.provider.base_url.rstrip("/") == base_url.rstrip("/")
    ):
        api_key = state.cfg.provider.api_key or ""
    profile = ModelProfile(
        id=uuid.uuid4().hex[:8],
        name=request["name"] or request["model"],
        provider=cast(ProviderName, provider_name),
        base_url=base_url,
        model=request["model"],
        api_key=api_key,
        api_key_env=str(body.get("api_key_env") or "").strip(),
        api_keys=api_keys,
        fallback_models=fallback_models,
        small_model=small_model,
        capabilities=capabilities.model_copy(deep=True),
    )
    state.cfg.model_profiles.append(profile)
    return profile


def _handle_models_save_locked(handler: HandlerBase, body: dict) -> None:
    request, error = _parse_model_request(body)
    if error:
        handler._json(400, {"error": error})
        return
    state = _route_state(handler)
    api_keys, fallback_models, small_model = _parse_resilience(body)
    existing = next(
        (profile for profile in state.cfg.model_profiles if profile.id == request["id"]),
        None,
    )
    capabilities, caps_error = _parse_capabilities(
        body, request["provider_name"], request["model"], existing
    )
    if caps_error:
        handler._json(400, {"error": caps_error})
        return
    if existing is not None:
        _update_model_profile(
            existing, body, request, api_keys, fallback_models, small_model, capabilities
        )
        profile = existing
    else:
        profile = _new_model_profile(
            state, body, request, api_keys, fallback_models, small_model, capabilities
        )
    _save_config(state.cfg)
    handler._json(200, {"ok": True, "id": profile.id})


def _handle_models_delete(handler: HandlerBase, body: dict) -> None:
    with _route_state(handler).settings_lock:
        _handle_models_delete_locked(handler, body)


def _handle_models_delete_locked(handler: HandlerBase, body: dict) -> None:
    state = _route_state(handler)
    pid = str(body.get("id") or "").strip()
    before = len(state.cfg.model_profiles)
    state.cfg.model_profiles = [
        p for p in state.cfg.model_profiles if p.id != pid
    ]
    if len(state.cfg.model_profiles) == before:
        handler._json(404, {"error": "unknown profile"})
        return
    if state.cfg.active_profile_id == pid:
        state.cfg.active_profile_id = ""
    _save_config(state.cfg)
    handler._json(200, {"ok": True})


def _handle_models_activate(handler: HandlerBase, body: dict) -> None:
    state = _route_state(handler)
    with state.settings_lock:
        if not state.turn_lock.acquire(blocking=False):
            handler._json(409, {"error": "agent is busy"})
            return
        try:
            _handle_models_activate_locked(handler, body)
        finally:
            state.turn_lock.release()


def _handle_models_activate_locked(handler: HandlerBase, body: dict) -> None:
    state = _route_state(handler)
    if state.busy:
        handler._json(409, {"error": "agent is busy"})
        return
    pid = str(body.get("id") or "").strip()
    profile = next(
        (p for p in state.cfg.model_profiles if p.id == pid), None
    )
    if not profile:
        handler._json(404, {"error": "unknown profile"})
        return
    activate_model_profile(state.cfg, profile)
    _save_config(state.cfg)
    _bind_session_profile(state, profile.id, model=profile.model)
    try:
        state.rebuild_loop(session_id=state.session_id)
    except SparkError as exc:
        handler._json(400, {"error": str(exc)})
        return
    handler._json(200, {"ok": True, "status": state.status()})


def _bind_session_profile(state, profile_id: str, model: str = "") -> None:
    """Keep the current session's own model binding in sync with activation.

    Unit tests use a lightweight state stub without a store; the binding is a
    web persistence concern, so a missing store must not break activation.
    """
    sid = str(getattr(state, "session_id", "") or "")
    store = getattr(state, "store", None)
    if store is not None and sid:
        store.set_session_model_profile(sid, profile_id, model=model or None)
    runtime = state.runtime_for(sid) if hasattr(state, "runtime_for") else None
    if runtime is not None:
        runtime.model_profile_id = profile_id


def _profile_testable(profile) -> bool:
    return bool(profile.base_url.strip() and profile.provider in _TESTABLE_PROVIDERS)


def _profile_api_key(profile) -> str:
    """Resolve a profile's own credential without leaking it to the client."""
    if profile.api_key:
        return profile.api_key
    if profile.api_key_env:
        value = os.environ.get(profile.api_key_env, "")
        if value:
            return value
    for key in profile.api_keys:
        if key.strip():
            return key
    return ""


def _handle_models_test(handler: HandlerBase, body: dict) -> None:
    state = _route_state(handler)
    pid = str(body.get("id") or "").strip()
    profile = next((p for p in state.cfg.model_profiles if p.id == pid), None)
    if not profile:
        handler._json(404, {"error": "unknown profile"})
        return
    if not _profile_testable(profile):
        handler._json(
            400,
            {
                "error": (
                    "该档案不是可探活的 OpenAI 兼容端点；"
                    "请填写 Base URL，或直接在对话中验证原生 Provider"
                )
            },
        )
        return
    api_key = _profile_api_key(profile)
    if not api_key:
        handler._json(
            400,
            {
                "error": "该档案没有 API Key；请编辑档案填入，或设置其 api_key_env 环境变量"
            },
        )
        return
    try:
        rounds = max(1, min(int(body.get("rounds", 1)), 3))
    except (TypeError, ValueError):
        rounds = 1
    slots = getattr(state, "test_probe_semaphore", _PROFILE_TEST_SEMAPHORE)
    if not slots.acquire(blocking=False):
        handler._json(429, {"error": "too many profile tests; retry later"})
        return
    try:
        result = _asyncio.run(
            _asyncio.wait_for(
                probe_provider(
                    base_url=profile.base_url,
                    api_key=api_key,
                    model=profile.model,
                    rounds=rounds,
                ),
                timeout=_PROFILE_TEST_TIMEOUT_SEC,
            )
        )
    except _asyncio.TimeoutError:
        handler._json(504, {"ok": False, "error": "profile test timed out"})
        return
    except Exception as exc:  # noqa: BLE001 - top-level diagnostic boundary
        handler._json(
            502,
            {"ok": False, "error": f"profile test failed: {type(exc).__name__}"},
        )
        return
    finally:
        slots.release()
    handler._json(200 if result.ok else 502, result.public_dict())


DEMO_PROFILE_ID = "__last_real__"


def _handle_demo_toggle(handler: HandlerBase, body: dict) -> None:
    """一键进入/退出 Mock 展示模式，且不丢失进入前的真实配置。

    ``mock`` 只作为显式展示态存在：进入时把当前真实 provider 存成
    一个专用档案，退出时原样恢复。缺 Key / 模型未下载等错误由
    ``status().model_status`` 如实返回，不在这里兜底成 Mock。
    """
    state = _route_state(handler)
    with state.settings_lock:
        if not state.turn_lock.acquire(blocking=False):
            handler._json(409, {"error": "agent is busy"})
            return
        try:
            demo = body.get("demo")
            if not isinstance(demo, bool):
                handler._json(400, {"error": "demo must be true or false"})
                return
            if demo:
                if state.cfg.provider.name != "mock":
                    from spark.config import ModelProfile

                    saved = next(
                        (p for p in state.cfg.model_profiles if p.id == DEMO_PROFILE_ID),
                        None,
                    )
                    if saved is None:
                        saved = ModelProfile(id=DEMO_PROFILE_ID)
                        state.cfg.model_profiles.append(saved)
                    saved.name = "真实模型（进入演示前）"
                    saved.provider = state.cfg.provider.name
                    saved.base_url = state.cfg.provider.base_url
                    saved.model = state.cfg.provider.model
                    saved.api_key = state.cfg.provider.api_key or ""
                    saved.api_key_env = state.cfg.provider.api_key_env
                    saved.api_keys = state.cfg.provider.api_keys.copy()
                    saved.fallback_models = state.cfg.provider.fallback_models.copy()
                    saved.small_model = state.cfg.provider.small_model
                    saved.capabilities = state.cfg.provider.capabilities.model_copy(deep=True)
                state.cfg.provider.name = "mock"
                state.cfg.provider.base_url = ""
                state.cfg.provider.model = "mock"
                state.cfg.provider.api_key = None
                state.cfg.provider.api_key_env = ""
                state.cfg.provider.capabilities = infer_capabilities("mock", "mock")
                state.cfg.active_profile_id = ""
                _bind_session_profile(state, "")
            else:
                from spark.config import activate_model_profile

                saved = next(
                    (p for p in state.cfg.model_profiles if p.id == DEMO_PROFILE_ID),
                    None,
                )
                if saved is None:
                    handler._json(
                        409,
                        {
                            "error": "没有可恢复的真实模型：请先在「设置 → 模型」配置真实 provider 并保存，再进入演示模式。",
                        },
                    )
                    return
                activate_model_profile(state.cfg, saved)
                _bind_session_profile(state, str(saved.id or ""))
            _save_config(state.cfg)
            try:
                state.rebuild_loop(session_id=state.session_id)
            except SparkError as exc:
                handler._json(400, {"error": str(exc)})
                return
            handler._json(200, {"ok": True, "demo_mode": state.cfg.provider.name == "mock", "status": state.status()})
        finally:
            state.turn_lock.release()
