"""设置保存（/api/settings）与模型探活（/api/test）。

从单文件 ``_handlers.py`` 按域拆出，行为不变；导入路径经
``spark.web._handlers`` facade 保持稳定。
"""

from __future__ import annotations

import asyncio as _asyncio
import logging
import re as _re
import threading as _threading
from dataclasses import dataclass
from typing import Any, Literal, cast

from pydantic import TypeAdapter, ValidationError

from spark.asyncutil import run_coroutine_sync
from spark.config import (
    ApprovalMode,
    HookConfig,
    ProviderName,
    SandboxMode,
    SparkConfig,
    require_api_key,
)
from spark.errors import ConfigError, SparkError
from spark.providers.probe import discover_models, probe_provider
from spark.sandbox import WorkdirSandbox, safe_bare_filename
from spark.web._handlers_common import _save_config
from spark.web._httpbase import HandlerBase
from spark.web._routing import _route_state
from spark.web.device_admin import reject_denied_settings
from spark.web.utils import (
    HOOK_EVENTS,
    MCP_REDACTED_HEADER,
    _probe_target_allowed,
    parse_mcp_servers,
)

_ENV_NAME_RE = _re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_SPARK_CONFIG_ADAPTER: TypeAdapter[SparkConfig] = TypeAdapter(SparkConfig)


def _audit(kind: str, **fields: Any) -> None:
    """审计写入失败不影响设置保存（与 hooks 同一纪律）。"""
    try:
        from spark import audit

        audit.record(kind, **fields)
    except Exception:  # noqa: BLE001 - audit must never break settings
        logging.getLogger(__name__).debug("settings audit failed", exc_info=True)
# 只读配置段：读写路径需要独立的权限模型（deny 跨层优先、档案激活会改审批
# 语义），半成品写路径比不支持更危险。这里显式拒绝而不是静默忽略——静默
# 忽略会让调用方以为保存成功。设计见 docs/API.md。
_READ_ONLY_SETTINGS_SECTIONS = (
    "permission_rules",
    "permission_scopes",
    "approval_profiles",
    "active_approval_profile_id",
)


def _validation_error_message(exc: ValidationError) -> str:
    """把 pydantic 错误压成一条可展示文案（字段名 + 原因）。"""
    errors = exc.errors()
    if not errors:
        return "invalid value"
    first = errors[0]
    location = ".".join(str(part) for part in first.get("loc", ())) or "config"
    return f"{location}: {first.get('msg', 'invalid value')}"


def _openai_key_error(
    state, *, same_target: bool, api_key: str, api_key_env: str | None
) -> str | None:
    if not same_target and not api_key and not api_key_env:
        return "api_key or api_key_env is required when changing provider or endpoint"
    available = api_key or (state.cfg.provider.api_key if same_target else "") or ""
    if not available and not api_key_env:
        try:
            available = require_api_key(state.cfg) or ""
        except ConfigError:
            return "api_key is required"
    return None


def _resolve_provider_fields(
    state,
    provider_name: str,
    base_url: str,
    model: str,
    api_key: str,
    api_key_env: str | None = None,
) -> tuple[str, str | None]:
    """校验 provider 字段，返回**要持久化的** api_key 与错误。"""
    if provider_name not in {"openai_compat", "ollama", "llama_cpp", "mock"}:
        return api_key, "provider must be openai_compat, ollama, llama_cpp or mock"
    if provider_name == "llama_cpp":
        return "", None
    if not base_url or not model:
        return api_key, "base_url and model are required"
    same_target = (
        provider_name == state.cfg.provider.name
        and base_url == state.cfg.provider.base_url
    )
    if provider_name != "openai_compat":
        # 同端点保留已存密钥（供 Ollama 兼容网关使用），跨端点清空。
        return (state.cfg.provider.api_key or "") if same_target else "", None
    error = _openai_key_error(
        state, same_target=same_target, api_key=api_key, api_key_env=api_key_env
    )
    if error is not None:
        return api_key, error
    return api_key or (state.cfg.provider.api_key or "" if same_target else ""), None

def _agent_validation_error(approval: str, sandbox_mode: str, effort: str) -> str | None:
    if approval not in {"suggest", "auto-edit", "full-auto", "plan-only", "approve-plan", "manual"}:
        return "approval must be suggest, auto-edit, full-auto, plan-only, approve-plan or manual"
    if sandbox_mode not in {
        "sandbox-only",
        "workspace",
        "full-access",
        "unrestricted",
    }:
        return "sandbox_mode must be sandbox-only, workspace, full-access or unrestricted"
    if effort not in {"low", "medium", "high"}:
        return "effort must be low, medium or high"
    return None


def _browser_validation_error(
    engine: str, profile: str, cdp_endpoint: str, site_rules: list[str]
) -> str | None:
    if engine not in {"chromium", "chrome", "msedge", "firefox", "webkit"}:
        return "browser_engine must be chromium, chrome, msedge, firefox or webkit"
    if profile and (
        len(profile) > 64
        or profile in {".", ".."}
        or "/" in profile
        or "\\" in profile
    ):
        return "browser_profile may only contain letters, digits, dot, underscore or hyphen"
    if cdp_endpoint and engine not in {"chromium", "chrome", "msedge"}:
        return "browser_cdp_endpoint requires a Chromium / Chrome / Edge engine"
    if cdp_endpoint and not cdp_endpoint.startswith(
        ("http://", "https://", "ws://", "wss://")
    ):
        return "browser_cdp_endpoint must start with http://, https://, ws:// or wss://"
    from spark.browser_policy import validate_site_rules

    site_error = validate_site_rules(site_rules)
    if site_error:
        return site_error
    return None


def _parse_agent_numbers(agent_in: dict, state) -> dict[str, Any] | str:
    """解析 agent 数值字段；失败返回错误字符串。

    只做类型转换，范围交给 :func:`_validate_candidate`（与 ``config.py`` 的
    ``ge``/``le`` 同源）。此前在这里静默钳制下限，越界值被"修正"后 200 落盘，
    下次 ``load_config`` 直接抛 ConfigError 并自愈重置——用户看到的是设置丢失。
    """
    try:
        shell_timeout_sec = int(
            agent_in.get("shell_timeout_sec", state.cfg.agent.shell_timeout_sec)
        )
        max_tool_rounds = int(
            agent_in.get("max_tool_rounds", state.cfg.agent.max_tool_rounds)
        )
        max_output_chars = int(
            agent_in.get("max_output_chars", state.cfg.agent.max_output_chars)
        )
        repeat_in = int(
            agent_in.get("max_repeat_calls", state.cfg.agent.max_repeat_calls)
        )
        token_in = int(
            agent_in.get("max_turn_tokens", state.cfg.agent.max_turn_tokens)
        )
        cost_in = float(
            agent_in.get("max_session_cost_usd", state.cfg.agent.max_session_cost_usd)
        )
        goal_auto_turns = int(
            agent_in.get("goal_auto_turns", state.cfg.agent.goal_auto_turns)
        )
        queue_daily_limit = int(
            agent_in.get("queue_daily_limit", state.cfg.agent.queue_daily_limit)
        )
        queue_daily_cost_usd = float(
            agent_in.get(
                "queue_daily_cost_usd", state.cfg.agent.queue_daily_cost_usd
            )
        )
        queue_workers = int(
            agent_in.get("queue_workers", state.cfg.agent.queue_workers)
        )
        queue_task_timeout_sec = int(
            agent_in.get(
                "queue_task_timeout_sec", state.cfg.agent.queue_task_timeout_sec
            )
        )
    except (TypeError, ValueError):
        return "invalid agent numbers"
    return {
        "shell_timeout_sec": shell_timeout_sec,
        "max_tool_rounds": max_tool_rounds,
        "max_output_chars": max_output_chars,
        "repeat_in": repeat_in,
        "token_in": token_in,
        "cost_in": cost_in,
        "goal_auto_turns": goal_auto_turns,
        "queue_daily_limit": queue_daily_limit,
        "queue_daily_cost_usd": queue_daily_cost_usd,
        "queue_workers": queue_workers,
        "queue_task_timeout_sec": queue_task_timeout_sec,
    }


def _context_updates(context_in: Any) -> tuple[dict[str, Any], str | None]:
    """Project 页上下文设置：返回 (updates, error)。非 dict 输入视为不更新。

    范围校验同样下沉到 ``_validate_candidate``：这里只做类型转换，避免两套
    边界各说各话。
    """
    updates: dict[str, Any] = {}
    if not isinstance(context_in, dict):
        return updates, None
    try:
        for key, convert in (
            ("compact_threshold", float),
            ("max_context_tokens", int),
            ("keep_recent_messages", int),
            ("history_budget_chars", int),
            ("max_fragment_chars", int),
            ("repo_map_max_chars", int),
            ("knowledge_top_k", int),
            ("knowledge_max_chars", int),
        ):
            if key in context_in:
                updates[key] = convert(context_in[key])
        if "repo_map_enabled" in context_in:
            updates["repo_map_enabled"] = bool(context_in["repo_map_enabled"])
        if "knowledge_enabled" in context_in:
            updates["knowledge_enabled"] = bool(context_in["knowledge_enabled"])
        if "agents_md" in context_in:
            name = str(context_in["agents_md"] or "").strip()
            if not name:
                raise ValueError("agents_md is required")
            if safe_bare_filename(name) is None:
                raise ValueError("agents_md must be a bare filename inside the workdir")
            updates["agents_md"] = name
    except (TypeError, ValueError) as exc:
        return {}, f"invalid context setting: {exc}"
    return updates, None


def _memory_updates(memory_in: Any) -> tuple[dict[str, Any], str | None]:
    """记忆 tab 配置：返回 (updates, error)。非 dict 输入视为不更新。"""
    updates: dict[str, Any] = {}
    if not isinstance(memory_in, dict):
        return updates, None
    try:
        if "enabled" in memory_in:
            updates["enabled"] = bool(memory_in["enabled"])
        for key in ("top_k", "capacity"):
            if key in memory_in:
                updates[key] = int(memory_in[key])
        if "embedding_model" in memory_in:
            name = str(memory_in["embedding_model"] or "").strip()
            if not name:
                raise ValueError("embedding_model is required")
            updates["embedding_model"] = name
        if "auto_extract" in memory_in:
            updates["auto_extract"] = bool(memory_in["auto_extract"])
        if "embedding_enabled" in memory_in:
            updates["embedding_enabled"] = bool(memory_in["embedding_enabled"])
        if "embedding_base_url" in memory_in:
            updates["embedding_base_url"] = str(
                memory_in["embedding_base_url"] or ""
            ).strip()
        if "rerank_model" in memory_in:
            updates["rerank_model"] = str(memory_in["rerank_model"] or "").strip()
        # 空串 = 保留已存密钥（与 provider.api_key 同一契约），不把密钥抹掉。
        explicit_key = str(memory_in.get("embedding_api_key") or "").strip()
        if explicit_key:
            updates["embedding_api_key"] = explicit_key
    except (TypeError, ValueError) as exc:
        return {}, f"invalid memory setting: {exc}"
    return updates, None


_TEST_PROBE_SEMAPHORE = _threading.BoundedSemaphore(2)
_MAX_TEST_BASE_URL_CHARS = 2048
_MAX_TEST_MODEL_CHARS = 256
_MAX_TEST_API_KEY_CHARS = 4096


def _mcp_http_snapshot(state) -> dict[str, tuple[str, dict[str, str]]]:
    """Map server name to its saved URL and lowercase header names."""
    existing: dict[str, tuple[str, dict[str, str]]] = {}
    for server in state.cfg.mcp_servers:
        if server.http is not None:
            existing[server.name] = (
                server.http.url.strip(),
                {name.lower(): value for name, value in server.http.headers.items()},
            )
    return existing


def _same_mcp_destination(previous_server, item: dict, transport: str, http_data: dict) -> bool:
    """Whether an edit still points at the same command/URL as the saved server."""
    if previous_server is None or transport != previous_server.transport:
        return False
    if transport == "stdio":
        return (
            str(item.get("command") or "").strip() == previous_server.command
            and item.get("args", []) == previous_server.args
        )
    return (
        previous_server.http is not None
        and str(http_data.get("url") or "").strip() == previous_server.http.url.strip()
    )


def _restore_mcp_env(
    item: dict,
    previous_server,
    same_destination: bool,
) -> dict[str, str] | None:
    """Merge saved env values back into an edited server, rejecting redacted edits."""
    env = item.get("env")
    if item.get("env_replace") is not True and previous_server is not None:
        if not same_destination and previous_server.env:
            raise ValueError("MCP env requires explicit replacement when changing server")
        env = {**previous_server.env, **(env if isinstance(env, dict) else {})}
    if not isinstance(env, dict):
        return None
    restored: dict[str, str] = {}
    for name, value in env.items():
        if value == MCP_REDACTED_HEADER:
            if (
                not same_destination
                or previous_server is None
                or name not in previous_server.env
            ):
                raise ValueError("redacted MCP env cannot be restored for changed server")
            restored[name] = previous_server.env[name]
        else:
            restored[name] = value
    return restored


def _restore_mcp_headers(
    item: dict,
    http: dict,
    existing: dict[str, tuple[str, dict[str, str]]],
) -> dict[str, str] | None:
    """Restore redacted HTTP headers only when the URL still matches the saved one."""
    headers = http.get("headers")
    if not isinstance(headers, dict):
        return None
    previous_url, previous = existing.get(str(item.get("name") or ""), ("", {}))
    current_url = str(http.get("url") or "").strip()
    can_restore = current_url == previous_url
    restored: dict[str, str] = {}
    for name, value in headers.items():
        key = str(name)
        if value != MCP_REDACTED_HEADER:
            restored[key] = str(value)
        elif can_restore and key.lower() in previous:
            restored[key] = previous[key.lower()]
    return restored


def _restore_redacted_mcp_headers(state, mcp_in: list) -> list:
    existing = _mcp_http_snapshot(state)
    restored: list = []
    for item in mcp_in:
        if not isinstance(item, dict):
            restored.append(item)
            continue
        copy = dict(item)
        previous_server = next(
            (server for server in state.cfg.mcp_servers if server.name == str(item.get("name") or "")),
            None,
        )
        transport = str(item.get("transport") or "stdio").strip() or "stdio"
        http_data: dict = item["http"] if isinstance(item.get("http"), dict) else {}
        same_destination = _same_mcp_destination(previous_server, item, transport, http_data)
        env = _restore_mcp_env(item, previous_server, same_destination)
        if env is not None:
            copy["env"] = env
        http = item.get("http")
        if isinstance(http, dict):
            http_copy = dict(http)
            restored_headers = _restore_mcp_headers(item, http, existing)
            if restored_headers is not None:
                http_copy["headers"] = restored_headers
            copy["http"] = http_copy
        restored.append(copy)
    return restored


def _parse_mcp_servers_for_state(state, mcp_in: Any) -> tuple[list | None, str | None]:
    if not isinstance(mcp_in, list):
        return None, None
    try:
        return parse_mcp_servers(_restore_redacted_mcp_headers(state, mcp_in)), None
    except ValueError as exc:
        return None, str(exc)


def _apply_mcp_servers(state, mcp_in: Any) -> tuple[list[str], str | None]:
    """更新 MCP servers 并重启；返回 (mcp_errors, fatal_error)。非 list 输入不更新。"""
    servers, error = _parse_mcp_servers_for_state(state, mcp_in)
    if error or servers is None:
        return [], error
    old_names = [server.name for server in state.cfg.mcp_servers]
    new_names = [server.name for server in servers]
    state.cfg.mcp_servers = servers
    _audit(
        "mcp_settings_changed",
        servers=new_names,
        added=[name for name in new_names if name not in old_names],
        removed=[name for name in old_names if name not in new_names],
    )
    try:
        return state.boot_mcp(), None
    except Exception as exc:  # aqg: top-level boundary
        return [f"MCP boot failed: {exc}"], None


def _parse_hooks(
    hooks_in: Any, existing: list[HookConfig] | None = None
) -> tuple[list[HookConfig] | None, str | None]:
    """校验 hooks 列表；返回 (parsed, error)。非 list 输入返回 (None, None) 表示不更新。

    ``on_deny`` 缺省时沿用同名同事件的既有 hook（UI 未必回传该字段），否则
    任何一次 Web 保存都会把用户配置的 ``warn`` 悄悄改回 ``block``。
    """
    if not isinstance(hooks_in, list):
        return None, None
    previous: dict[tuple[str, str], str] = {
        (hook.event, hook.command): hook.on_deny for hook in (existing or [])
    }
    parsed_hooks: list[HookConfig] = []
    for item in hooks_in:
        if not isinstance(item, dict):
            return None, "invalid hook entry"
        event_name = str(item.get("event") or "").strip()
        command = str(item.get("command") or "").strip()
        if event_name not in HOOK_EVENTS or not command:
            return None, (
                f"invalid hook: event must be one of "
                f"{', '.join(HOOK_EVENTS)} and command is required"
            )
        try:
            timeout_sec = max(1, int(item.get("timeout_sec") or 15))
        except (TypeError, ValueError):
            return None, "invalid hook timeout_sec"
        raw_args = item.get("args") or []
        if not isinstance(raw_args, list):
            return None, "invalid hook args"
        if "on_deny" in item and item["on_deny"] not in (None, ""):
            on_deny = str(item["on_deny"]).strip()
            if on_deny not in ("warn", "block"):
                return None, "invalid hook on_deny: must be warn or block"
        else:
            on_deny = previous.get((event_name, command), "block")
        parsed_hooks.append(
            HookConfig(
                event=event_name,
                command=command,
                args=[str(part) for part in raw_args],
                name=str(item.get("name") or "")[:120],
                timeout_sec=timeout_sec,
                on_deny=cast(Literal["warn", "block"], on_deny),
            )
        )
    return parsed_hooks, None


def _agent_text(agent_in: dict, key: str, fallback: object) -> str:
    return str(agent_in.get(key) or fallback).strip()


def _agent_optional(agent_in: dict, key: str, fallback: object) -> str:
    return str(agent_in.get(key, fallback) or "").strip()


def _site_rules(state, agent_in: dict) -> list[str]:
    raw = agent_in.get("browser_site_rules", state.cfg.agent.browser_site_rules)
    if isinstance(raw, str):
        raw = raw.splitlines()
    if isinstance(raw, list):
        return [str(line).strip() for line in raw if str(line).strip()]
    return list(state.cfg.agent.browser_site_rules)


def _extract_request_fields(state, body: dict) -> dict[str, Any]:
    """从请求体提取本次保存的全部标量字段（缺省回落当前配置）。"""
    provider_raw = body.get("provider")
    provider_in: dict = provider_raw if isinstance(provider_raw, dict) else {}
    memory_raw = body.get("memory")
    agent_raw = body.get("agent")
    agent_in: dict = agent_raw if isinstance(agent_raw, dict) else {}
    replay_in = body.get("replay")
    updater_in = body.get("updater")
    return {
        "provider_in": provider_in,
        "agent_in": agent_in,
        "base_url": str(
            provider_in.get("base_url") or body.get("base_url") or state.cfg.provider.base_url
        ).strip(),
        "model": str(
            provider_in.get("model") or body.get("model") or state.cfg.provider.model
        ).strip(),
        "api_key": str(provider_in.get("api_key") or body.get("api_key") or "").strip(),
        "provider_name": str(provider_in.get("name") or state.cfg.provider.name).strip(),
        "api_key_env": (
            str(provider_in["api_key_env"]).strip() if "api_key_env" in provider_in else None
        ),
        "approval": _agent_text(agent_in, "approval", state.cfg.agent.approval),
        "sandbox_mode": _agent_text(agent_in, "sandbox_mode", state.cfg.agent.sandbox_mode),
        "effort": _agent_text(agent_in, "effort", state.cfg.agent.effort),
        "tool_preset": _agent_text(agent_in, "tool_preset", state.cfg.agent.tool_preset),
        "browser_engine": _agent_text(agent_in, "browser_engine", state.cfg.agent.browser_engine),
        "browser_profile": _agent_optional(agent_in, "browser_profile", state.cfg.agent.browser_profile),
        "browser_cdp_endpoint": _agent_optional(agent_in, "browser_cdp_endpoint", state.cfg.agent.browser_cdp_endpoint),
        "browser_headless": bool(
            agent_in.get("browser_headless", state.cfg.agent.browser_headless)
        ),
        "browser_site_rules": _site_rules(state, agent_in),
        "provider_resilience": (
            {
                "api_keys": provider_in.get("api_keys"),
                "fallback_models": provider_in.get("fallback_models"),
                "small_model": provider_in.get("small_model"),
            }
            if isinstance(provider_raw, dict)
            else {}
        ),
        "memory_in": memory_raw if isinstance(memory_raw, dict) else {},
        "replay_in": replay_in if isinstance(replay_in, dict) else {},
        "updater_in": updater_in if isinstance(updater_in, dict) else {},
    }

def _validate_candidate(cfg: SparkConfig) -> str | None:
    """用 ``config.py`` 的模型规则整体校验候选配置（单一事实来源）。

    设置端点此前每个字段各写一套边界，和 pydantic 的 ``ge``/``le`` 漂移后越界值
    会 200 落盘；下一次 ``load_config`` 抛 ConfigError 并走自愈重置。这里复用
    同一份模型定义，越界即返回错误文案，调用方回滚并返回 400。
    """
    try:
        _SPARK_CONFIG_ADAPTER.validate_python(cfg.model_dump())
    except ValidationError as exc:
        return f"invalid settings: {_validation_error_message(exc)}"
    return None


def _apply_provider_settings(cfg: SparkConfig, fields: dict[str, Any], same_target: bool) -> None:
    cfg.provider.name = cast(ProviderName, fields["provider_name"])
    cfg.provider.base_url = fields["base_url"]
    cfg.provider.model = fields["model"]
    cfg.provider.api_key = fields["api_key"] or None
    # 环境变量绑定与档案激活（``activate_model_profile``）同一语义：显式提交即
    # 覆盖；切换端点而未提交则清空——旧端点绑定的变量名对新主机没有意义，
    # 留着会让 ``env_api_key`` 把旧端点的环境凭据发给新地址。
    if fields.get("api_key_env") is not None:
        cfg.provider.api_key_env = fields["api_key_env"]
    elif not same_target:
        cfg.provider.api_key_env = ""
    resilience = fields.get("provider_resilience") or {}
    if "api_keys" in resilience and resilience["api_keys"] is not None:
        raw_keys = resilience["api_keys"]
        cfg.provider.api_keys = (
            [str(item).strip() for item in raw_keys if str(item).strip()]
            if isinstance(raw_keys, list)
            else []
        )
    if "fallback_models" in resilience and resilience["fallback_models"] is not None:
        raw_fallback = resilience["fallback_models"]
        cfg.provider.fallback_models = (
            [str(item).strip() for item in raw_fallback if str(item).strip()]
            if isinstance(raw_fallback, list)
            else []
        )
    if resilience.get("small_model") is not None:
        cfg.provider.small_model = str(resilience["small_model"] or "").strip()
    # The settings form is the direct-provider path.  Leaving an old
    # active_profile_id here would let a stale profile override these fields on
    # the next load; profile activation is an explicit action instead.
    cfg.active_profile_id = ""


def _apply_agent_settings(
    cfg: SparkConfig,
    fields: dict[str, Any],
    numbers: dict[str, Any],
    display_flags: dict[str, bool],
    protected_paths_update: list[str] | None,
    system_prompt: str,
) -> None:
    cfg.agent.approval = cast(ApprovalMode, fields["approval"])
    cfg.agent.sandbox_mode = cast(SandboxMode, fields["sandbox_mode"])
    cfg.agent.effort = cast(Literal["low", "medium", "high"], fields["effort"])
    cfg.agent.tool_preset = cast(Literal["full", "coding"], fields["tool_preset"])
    cfg.agent.browser_engine = cast(
        Literal["chromium", "chrome", "msedge", "firefox", "webkit"],
        fields["browser_engine"],
    )
    cfg.agent.browser_profile = fields["browser_profile"]
    cfg.agent.browser_cdp_endpoint = fields["browser_cdp_endpoint"]
    cfg.agent.browser_headless = fields["browser_headless"]
    cfg.agent.browser_site_rules = fields["browser_site_rules"]
    cfg.agent.shell_timeout_sec = numbers["shell_timeout_sec"]
    cfg.agent.max_tool_rounds = numbers["max_tool_rounds"]
    cfg.agent.max_output_chars = numbers["max_output_chars"]
    cfg.agent.max_repeat_calls = numbers["repeat_in"]
    cfg.agent.max_turn_tokens = numbers["token_in"]
    cfg.agent.max_session_cost_usd = numbers["cost_in"]
    cfg.agent.goal_auto_turns = numbers["goal_auto_turns"]
    cfg.agent.queue_daily_limit = numbers["queue_daily_limit"]
    cfg.agent.queue_daily_cost_usd = numbers["queue_daily_cost_usd"]
    cfg.agent.queue_workers = numbers["queue_workers"]
    cfg.agent.queue_task_timeout_sec = numbers["queue_task_timeout_sec"]
    cfg.agent.system_prompt = system_prompt
    for key, value in display_flags.items():
        setattr(cfg.agent, key, value)
    if protected_paths_update is not None:
        cfg.agent.protected_paths = protected_paths_update


def _apply_optional_sections(
    cfg: SparkConfig,
    fields: dict[str, Any],
    context_updates: dict[str, Any],
    memory_updates: dict[str, Any],
    parsed_hooks: list[HookConfig] | None,
    parsed_mcp: list | None,
) -> None:
    for key, value in context_updates.items():
        # Field types were validated above; setattr keeps this version-tolerant
        # if a new context field is added to the model.
        setattr(cfg.context, key, value)  # type: ignore[arg-type]
    for key, value in memory_updates.items():
        setattr(cfg.memory, key, value)  # type: ignore[arg-type]
    replay_in = fields.get("replay_in") or {}
    if "enabled" in replay_in:
        cfg.replay.enabled = bool(replay_in["enabled"])
    updater_in = fields.get("updater_in") or {}
    if "mode" in updater_in:
        cfg.updater.mode = cast(Literal["notify", "off"], updater_in["mode"])
    if parsed_hooks is not None:
        cfg.hooks = parsed_hooks
    if parsed_mcp is not None:
        cfg.mcp_servers = parsed_mcp


def _apply_queue_limits(state) -> None:
    queue = getattr(state, "queue", None)
    if queue is None:
        return
    if hasattr(queue, "set_daily_limit"):
        queue.set_daily_limit(state.cfg.agent.queue_daily_limit)
    if hasattr(queue, "set_daily_cost_limit"):
        queue.set_daily_cost_limit(state.cfg.agent.queue_daily_cost_usd)
    if hasattr(queue, "set_task_timeout"):
        queue.set_task_timeout(state.cfg.agent.queue_task_timeout_sec)


def _apply_validated_settings(
    state,
    fields: dict[str, Any],
    numbers: dict[str, Any],
    display_flags: dict[str, bool],
    protected_paths_update: list[str] | None,
    system_prompt: str,
    context_updates: dict[str, Any],
    memory_updates: dict[str, Any],
    parsed_hooks: list[HookConfig] | None,
    parsed_mcp: list | None = None,
) -> None:
    """全部校验通过后统一提交：任何失败都不会走到这里，不留下半改状态。"""
    cfg = state.cfg
    same_target = (
        fields["provider_name"] == cfg.provider.name
        and fields["base_url"] == cfg.provider.base_url
    )
    old_embedding_url = cfg.memory.embedding_base_url or cfg.provider.base_url
    new_embedding_url = (
        memory_updates.get("embedding_base_url", cfg.memory.embedding_base_url)
        or fields["base_url"]
    )
    if (
        old_embedding_url.rstrip("/") != new_embedding_url.rstrip("/")
        and "embedding_api_key" not in memory_updates
    ):
        memory_updates["embedding_api_key"] = ""
    _apply_provider_settings(cfg, fields, same_target)
    _apply_agent_settings(
        cfg,
        fields,
        numbers,
        display_flags,
        protected_paths_update,
        system_prompt,
    )
    _apply_optional_sections(
        cfg,
        fields,
        context_updates,
        memory_updates,
        parsed_hooks,
        parsed_mcp,
    )
    state.sandbox = WorkdirSandbox(state.workdir, state.cfg)
    _apply_queue_limits(state)


def _handle_settings(handler: HandlerBase, body: dict) -> None:
    if reject_denied_settings(handler, body):
        return
    state = _route_state(handler)
    with state.settings_lock:
        if not state.turn_lock.acquire(blocking=False):
            handler._json(409, {"error": "agent is busy"})
            return
        try:
            _handle_settings_locked(handler, body)
        finally:
            state.turn_lock.release()


@dataclass
class _PreparedSettings:
    fields: dict[str, Any]
    numbers: dict[str, Any]
    display_flags: dict[str, bool]
    protected_paths_update: list[str] | None
    system_prompt: str
    context_updates: dict[str, Any]
    memory_updates: dict[str, Any]
    parsed_hooks: list[HookConfig] | None
    parsed_mcp: list | None


def _display_flags(agent_in: dict) -> dict[str, bool]:
    return {
        key: bool(agent_in[key])
        for key in (
            "show_thinking",
            "show_tools",
            "show_plan",
            "show_context",
            "show_keywords",
            "show_notices",
            # 安全开关与展示开关同为布尔，走同一条"缺省即保持现状"的路径。
            "auto_review",
            "network_access",
            "format_on_write",
        )
        if key in agent_in
    }


def _protected_paths(agent_in: dict) -> list[str] | None:
    if "protected_paths" not in agent_in:
        return None
    raw = agent_in.get("protected_paths")
    if not isinstance(raw, list):
        return None
    return [str(item).strip() for item in raw if str(item).strip()]


def _validate_provider_agent_browser(
    state, fields: dict[str, Any]
) -> tuple[str, str | None]:
    """Resolve the persisted key and run the non-numeric field validators."""
    resolved_key, provider_error = _resolve_provider_fields(
        state,
        fields["provider_name"],
        fields["base_url"],
        fields["model"],
        fields["api_key"],
        fields.get("api_key_env"),
    )
    if provider_error:
        return "", provider_error
    agent_error = _agent_validation_error(
        fields["approval"], fields["sandbox_mode"], fields["effort"]
    )
    if agent_error:
        return "", agent_error
    if fields["tool_preset"] not in {"full", "coding"}:
        return "", "tool_preset must be full or coding"
    browser_error = _browser_validation_error(
        fields["browser_engine"],
        fields["browser_profile"],
        fields["browser_cdp_endpoint"],
        fields["browser_site_rules"],
    )
    if browser_error:
        return "", browser_error
    return resolved_key, None


def _unchanged_mcp(state, parsed_mcp: list | None) -> list | None:
    """Skip an MCP restart when the submitted config is byte-for-byte unchanged.

    A previous failed startup is retried on save instead of being frozen until
    the process restarts.
    """
    if parsed_mcp != state.cfg.mcp_servers:
        return parsed_mcp
    bridge = state.mcp_bridge
    retry_failed = bool(parsed_mcp) and (
        bridge is None or (bridge.startup_errors and not bridge.servers)
    )
    return None if not retry_failed else parsed_mcp


def _prepare_settings(
    state, body: dict
) -> tuple[_PreparedSettings | None, str | None]:
    """Validate the whole request without mutating ``state.cfg``."""
    fields = _extract_request_fields(state, body)
    agent_in: dict = fields["agent_in"]
    resolved_key, error = _validate_provider_agent_browser(state, fields)
    if error:
        return None, error

    display_flags = _display_flags(agent_in)
    protected_paths_update = _protected_paths(agent_in)
    numbers = _parse_agent_numbers(agent_in, state)
    if isinstance(numbers, str):
        return None, numbers
    system_prompt = (
        str(agent_in.get("system_prompt") or "")
        if "system_prompt" in agent_in
        else state.cfg.agent.system_prompt
    )
    context_updates, context_error = _context_updates(body.get("context"))
    if context_error:
        return None, context_error
    memory_updates, memory_error = _memory_updates(fields["memory_in"])
    if memory_error:
        return None, memory_error

    api_key_env = fields.get("api_key_env")
    if api_key_env and not _ENV_NAME_RE.fullmatch(api_key_env):
        return None, "api_key_env must be a valid environment variable name"
    updater_mode = (fields.get("updater_in") or {}).get("mode")
    if updater_mode is not None and updater_mode not in {"notify", "off"}:
        return None, "updater.mode must be notify or off"
    parsed_hooks, hooks_error = _parse_hooks(body.get("hooks"), state.cfg.hooks)
    if hooks_error:
        return None, hooks_error
    parsed_mcp, mcp_error = _parse_mcp_servers_for_state(state, body.get("mcp_servers"))
    if mcp_error:
        return None, mcp_error
    parsed_mcp = _unchanged_mcp(state, parsed_mcp)

    same_target = (
        fields["provider_name"] == state.cfg.provider.name
        and fields["base_url"] == state.cfg.provider.base_url
    )
    # ``api_key`` 已由 _resolve_provider_fields 解析完毕：openai_compat 只写入用户
    # 真正提交或同端点已存的密钥（环境变量的值绝不落盘）；mock/ollama 不需要凭据，
    # 同端点保留旧值、跨端点清空，避免把旧端点的密钥带到新主机。
    if fields["provider_name"] == "openai_compat":
        fields["api_key"] = resolved_key
    else:
        fields["api_key"] = (state.cfg.provider.api_key or "") if same_target else ""
    if not same_target and fields["provider_resilience"].get("api_keys") is None:
        fields["provider_resilience"]["api_keys"] = []

    return (
        _PreparedSettings(
            fields=fields,
            numbers=numbers,
            display_flags=display_flags,
            protected_paths_update=protected_paths_update,
            system_prompt=system_prompt,
            context_updates=context_updates,
            memory_updates=memory_updates,
            parsed_hooks=parsed_hooks,
            parsed_mcp=parsed_mcp,
        ),
        None,
    )


def _rollback_settings(state, old_cfg, old_sandbox, old_loop, old_session, old_approver, old_bridge, parsed_mcp, candidate) -> None:
    for name in type(state.cfg).model_fields:
        setattr(state.cfg, name, getattr(old_cfg, name))
    state.sandbox, state.loop = old_sandbox, old_loop
    state.session_id, state.approver = old_session, old_approver
    state.mcp_bridge = old_bridge
    if old_bridge is not None and old_loop is not None and parsed_mcp is None:
        old_bridge.register_into(old_loop.registry)
        old_bridge.set_sampling_handler(old_loop.provider)
    if candidate is not None:
        try:
            run_coroutine_sync(candidate.close())
        except Exception:  # aqg: top-level boundary
            logging.getLogger(__name__).warning("MCP candidate cleanup failed", exc_info=True)


def _commit_settings(state, prepared: _PreparedSettings) -> tuple[int, str] | None:
    """Apply and persist; on any failure restore every mutated field."""
    old_cfg = state.cfg.model_copy(deep=True)
    old_sandbox, old_loop = state.sandbox, state.loop
    old_session, old_approver = state.session_id, state.approver
    old_bridge = state.mcp_bridge
    candidate = None
    try:
        _apply_validated_settings(
            state,
            prepared.fields,
            prepared.numbers,
            prepared.display_flags,
            prepared.protected_paths_update,
            prepared.system_prompt,
            prepared.context_updates,
            prepared.memory_updates,
            prepared.parsed_hooks,
            prepared.parsed_mcp,
        )
        # 整份候选配置按 config.py 的模型规则复核：任何越界/非法值在这里变成
        # 400 + 回滚，绝不落盘（此前越界值 200 落盘，下次启动被自愈重置）。
        candidate_error = _validate_candidate(state.cfg)
        if candidate_error:
            raise ConfigError(candidate_error)
        if prepared.parsed_mcp is not None:
            candidate = state.prepare_mcp(prepared.parsed_mcp)
            state.mcp_bridge = candidate
        state.rebuild_loop(session_id=state.session_id)
        _save_config(state.cfg)
    except Exception as exc:  # aqg: top-level boundary
        _rollback_settings(
            state,
            old_cfg,
            old_sandbox,
            old_loop,
            old_session,
            old_approver,
            old_bridge,
            prepared.parsed_mcp,
            candidate,
        )
        if isinstance(exc, SparkError):
            return 400, str(exc)
        return 500, "settings update failed"
    if prepared.parsed_mcp is not None and old_bridge is not None:
        try:
            run_coroutine_sync(old_bridge.close())
        except Exception:  # aqg: top-level boundary
            logging.getLogger(__name__).warning("Old MCP bridge cleanup failed", exc_info=True)
    return None


def _handle_settings_locked(handler: HandlerBase, body: dict) -> None:
    state = _route_state(handler)
    if state.busy:
        handler._json(409, {"error": "agent is busy"})
        return

    rejected = [key for key in _READ_ONLY_SETTINGS_SECTIONS if key in body]
    if rejected:
        handler._json(
            400,
            {
                "error": (
                    f"{', '.join(rejected)} is read-only over /api/settings; "
                    "edit config.toml (write API design in docs/API.md)"
                )
            },
        )
        return

    prepared, error = _prepare_settings(state, body)
    if error or prepared is None:
        handler._json(400, {"error": error or "invalid settings"})
        return
    commit_error = _commit_settings(state, prepared)
    if commit_error is not None:
        status, message = commit_error
        handler._json(status, {"error": message})
        return

    mcp_errors: list[str] = list(state.mcp_bridge.errors) if state.mcp_bridge else []
    handler._json(
        200,
        {
            "ok": True,
            "status": state.status(),
            "mcp_errors": mcp_errors,
            "config": state.full_config(),
        },
    )


TEST_PROBE_TIMEOUT_SEC = 120
DISCOVERY_TIMEOUT_SEC = 30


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
