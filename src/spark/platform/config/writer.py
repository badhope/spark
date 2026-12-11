"""Config TOML rendering and persistence."""

from __future__ import annotations

import importlib
import logging
import os
from pathlib import Path

import tomlkit

from spark.capabilities import ModelCapabilities
from spark.platform_compat import CREATE_NO_WINDOW
from spark.secrets import protect

from .models import (
    SparkConfig,
    default_config_path,
)

logger = logging.getLogger(__name__)


def _capabilities_table(caps: ModelCapabilities) -> tomlkit.items.Table:
    table = tomlkit.table()
    table.add("reasoning_levels", list(caps.reasoning_levels))
    table.add("default_reasoning", caps.default_reasoning)
    table.add("native_tools", caps.native_tools)
    table.add("structured_output", caps.structured_output)
    if caps.context_window:
        table.add("context_window", caps.context_window)
    return table

def _provider_table(cfg: SparkConfig) -> tomlkit.items.Table:
    provider = tomlkit.table()
    provider.add("name", cfg.provider.name)
    provider.add("base_url", cfg.provider.base_url or "")
    provider.add("model", cfg.provider.model or "")
    provider.add("api_key_env", cfg.provider.api_key_env or "")
    if cfg.provider.api_key:
        provider.add("api_key", protect(cfg.provider.api_key, "provider:default"))
    # 供应商韧性：漏写这三项会让「设置」保存后在下次启动静默丢失
    # （凭据池 / 回退链 / 小模型分工）。
    if cfg.provider.api_keys:
        provider.add(
            "api_keys",
            [protect(key, f"provider:pool:{index}") for index, key in enumerate(cfg.provider.api_keys)],
        )
    if cfg.provider.fallback_models:
        provider.add("fallback_models", list(cfg.provider.fallback_models))
    if cfg.provider.small_model:
        provider.add("small_model", cfg.provider.small_model)
    if cfg.provider.inline_model:
        provider.add("inline_model", cfg.provider.inline_model)
    if cfg.provider.stream_stall_timeout_sec != 30:
        provider.add("stream_stall_timeout_sec", cfg.provider.stream_stall_timeout_sec)
    provider.add("capabilities", _capabilities_table(cfg.provider.capabilities))
    return provider


def _agent_table(cfg: SparkConfig) -> tomlkit.items.Table:
    agent = tomlkit.table()
    agent.add("approval", cfg.agent.approval)
    agent.add("sandbox_mode", cfg.agent.sandbox_mode)
    agent.add("protected_paths", list(cfg.agent.protected_paths))
    if cfg.agent.extra_dirs:
        agent.add("extra_dirs", list(cfg.agent.extra_dirs))
    if cfg.agent.format_on_write:
        agent.add("format_on_write", cfg.agent.format_on_write)
    if cfg.agent.auto_review:
        agent.add("auto_review", cfg.agent.auto_review)
    if not cfg.agent.network_access:
        # 只在关掉时写，避免给现有配置文件平白加一行默认值。
        agent.add("network_access", cfg.agent.network_access)
    agent.add("shell_timeout_sec", cfg.agent.shell_timeout_sec)
    agent.add("max_tool_rounds", cfg.agent.max_tool_rounds)
    agent.add("queue_daily_cost_usd", cfg.agent.queue_daily_cost_usd)
    agent.add("queue_workers", cfg.agent.queue_workers)
    agent.add("tool_preset", cfg.agent.tool_preset)
    agent.add("max_repeat_calls", cfg.agent.max_repeat_calls)
    agent.add("max_turn_tokens", cfg.agent.max_turn_tokens)
    # Always written: saving 0 must overwrite a previously configured cap,
    # otherwise a user cannot remove a budget from the UI.
    agent.add("max_session_cost_usd", cfg.agent.max_session_cost_usd)
    agent.add("max_output_chars", cfg.agent.max_output_chars)
    agent.add("show_thinking", cfg.agent.show_thinking)
    agent.add("show_tools", cfg.agent.show_tools)
    agent.add("show_plan", cfg.agent.show_plan)
    agent.add("show_context", cfg.agent.show_context)
    agent.add("show_keywords", cfg.agent.show_keywords)
    agent.add("show_notices", cfg.agent.show_notices)
    agent.add("effort", cfg.agent.effort)
    agent.add("system_prompt", cfg.agent.system_prompt or "")
    if cfg.agent.browser_engine != "chromium":
        agent.add("browser_engine", cfg.agent.browser_engine)
    if cfg.agent.browser_profile:
        agent.add("browser_profile", cfg.agent.browser_profile)
    if cfg.agent.browser_cdp_endpoint:
        agent.add("browser_cdp_endpoint", cfg.agent.browser_cdp_endpoint)
    if not cfg.agent.browser_headless:
        agent.add("browser_headless", cfg.agent.browser_headless)
    if cfg.agent.browser_site_rules:
        agent.add("browser_site_rules", list(cfg.agent.browser_site_rules))
    if cfg.agent.status_items:
        # 有序项列表只在用户真的定制过时写入，保持配置文件干净。
        agent.add("status_items", list(cfg.agent.status_items))
    return agent


def _context_table(cfg: SparkConfig) -> tomlkit.items.Table:
    context = tomlkit.table()
    context.add("agents_md", cfg.context.agents_md)
    context.add("max_fragment_chars", cfg.context.max_fragment_chars)
    context.add("history_budget_chars", cfg.context.history_budget_chars)
    context.add("max_context_tokens", cfg.context.max_context_tokens)
    context.add("compact_threshold", cfg.context.compact_threshold)
    context.add("keep_recent_messages", cfg.context.keep_recent_messages)
    context.add("repo_map_enabled", cfg.context.repo_map_enabled)
    context.add("repo_map_max_chars", cfg.context.repo_map_max_chars)
    # 项目知识库检索参数：Web「知识库」页可改，漏写则保存后重启回到默认值。
    context.add("knowledge_enabled", cfg.context.knowledge_enabled)
    context.add("semantic_index_enabled", cfg.context.semantic_index_enabled)
    context.add("knowledge_top_k", cfg.context.knowledge_top_k)
    context.add("knowledge_max_chars", cfg.context.knowledge_max_chars)
    context.add("semantic_top_k", cfg.context.semantic_top_k)
    context.add("semantic_max_chars", cfg.context.semantic_max_chars)
    return context


def _memory_table(cfg: SparkConfig) -> tomlkit.items.Table:
    memory = tomlkit.table()
    memory.add("enabled", cfg.memory.enabled)
    memory.add("top_k", cfg.memory.top_k)
    memory.add("capacity", cfg.memory.capacity)
    memory.add("retention_days", cfg.memory.retention_days)
    memory.add("embedding_model", cfg.memory.embedding_model or "")
    memory.add("auto_extract", cfg.memory.auto_extract)
    memory.add("procedure_enabled", cfg.memory.procedure_enabled)
    # 嵌入/重排：默认关闭，但一旦用户开启就必须持久化，否则每次重启退回
    # 「关键词检索 + 无重排」，且 embedding_api_key 会静默丢失。
    memory.add("embedding_enabled", cfg.memory.embedding_enabled)
    memory.add("embedding_base_url", cfg.memory.embedding_base_url or "")
    if cfg.memory.embedding_api_key:
        memory.add(
            "embedding_api_key",
            protect(cfg.memory.embedding_api_key, "memory:embedding"),
        )
    memory.add("rerank_model", cfg.memory.rerank_model or "")
    return memory


def _mcp_servers_table(cfg: SparkConfig) -> tomlkit.items.Table | None:
    if not cfg.mcp_servers:
        return None
    mcp_aot = tomlkit.aot()
    for server in cfg.mcp_servers:
        srv_table = tomlkit.table(is_super_table=True)
        srv_table.add("name", server.name)
        if server.transport in {"sse", "streamable_http"}:
            srv_table.add("transport", server.transport)
            srv_table.add("readonly_tools", list(server.readonly_tools))
            if server.allowed_tools:
                srv_table.add("allowed_tools", list(server.allowed_tools))
            srv_table.add("max_calls_per_minute", server.max_calls_per_minute)
            srv_table.add("failure_threshold", server.failure_threshold)
            srv_table.add("cooldown_sec", server.cooldown_sec)
            if server.http:
                http = tomlkit.table()
                http.add("url", server.http.url)
                if server.http.headers:
                    http.add("headers", server.http.headers)
                http.add("timeout_sec", server.http.timeout_sec)
                srv_table.add("http", http)
        else:
            srv_table.add("command", server.command)
            srv_table.add("args", list(server.args))
            if server.env:
                srv_table.add("env", dict(server.env))
            srv_table.add("readonly_tools", list(server.readonly_tools))
            if server.allowed_tools:
                srv_table.add("allowed_tools", list(server.allowed_tools))
            srv_table.add("max_calls_per_minute", server.max_calls_per_minute)
            srv_table.add("failure_threshold", server.failure_threshold)
            srv_table.add("cooldown_sec", server.cooldown_sec)
        mcp_aot.append(srv_table)
    return tomlkit.table().add("servers", mcp_aot)


def _model_profiles_aot(cfg: SparkConfig) -> tomlkit.items.AoT | None:
    if not cfg.model_profiles:
        return None
    prof_aot = tomlkit.aot()
    for prof in cfg.model_profiles:
        pt = tomlkit.table()
        pt.add("id", prof.id)
        pt.add("name", prof.name)
        pt.add("provider", prof.provider)
        pt.add("base_url", prof.base_url or "")
        pt.add("model", prof.model or "")
        pt.add("api_key", protect(prof.api_key or "", f"profile:{prof.id}"))
        if "api_key_env" in prof.model_fields_set:
            pt.add("api_key_env", prof.api_key_env)
        # 档案级韧性字段：``spark profile use`` 会把它们同步到 provider，
        # 不持久化等于切换档案后凭据池/回退链凭空消失。
        if prof.api_keys:
            pt.add(
                "api_keys",
                [
                    protect(key, f"profile:{prof.id}:pool:{index}")
                    for index, key in enumerate(prof.api_keys)
                ],
            )
        if prof.fallback_models:
            pt.add("fallback_models", list(prof.fallback_models))
        if prof.small_model:
            pt.add("small_model", prof.small_model)
        pt.add("capabilities", _capabilities_table(prof.capabilities))
        prof_aot.append(pt)
    return prof_aot


def _plugins_table(cfg: SparkConfig) -> tomlkit.items.Table:
    table = tomlkit.table()
    table.add("enabled", list(cfg.plugins.enabled))
    table.add("require_signature", cfg.plugins.require_signature)
    return table


def _hooks_aot(cfg: SparkConfig) -> tomlkit.items.AoT | None:
    if not cfg.hooks:
        return None
    hook_aot = tomlkit.aot()
    for hook in cfg.hooks:
        ht = tomlkit.table()
        ht.add("event", hook.event)
        ht.add("command", hook.command)
        ht.add("args", list(hook.args))
        ht.add("name", hook.name or "")
        ht.add("timeout_sec", hook.timeout_sec)
        ht.add("on_deny", hook.on_deny or "")
        hook_aot.append(ht)
    return hook_aot


def _permission_rules_aot(cfg: SparkConfig) -> tomlkit.items.AoT | None:
    if not cfg.permission_rules:
        return None
    pr_aot = tomlkit.aot()
    for rule in cfg.permission_rules:
        rt = tomlkit.table()
        rt.add("action", rule.action)
        rt.add("resource", rule.resource)
        if rule.tool:
            rt.add("tool", rule.tool)
        pr_aot.append(rt)
    return pr_aot


def _approval_profiles_aot(cfg: SparkConfig) -> tomlkit.items.AoT | None:
    if not cfg.approval_profiles:
        return None
    ap_aot = tomlkit.aot()
    for profile in cfg.approval_profiles:
        pt = tomlkit.table()
        pt.add("id", profile.id)
        pt.add("name", profile.name)
        pt.add("approval", profile.approval)
        pt.add("tools", list(profile.tools))
        pt.add("system_prompt", profile.system_prompt or "")
        pt.add("model_profile_id", profile.model_profile_id or "")
        ap_aot.append(pt)
    return ap_aot


def save_config(cfg: SparkConfig, path: Path | None = None) -> Path:
    """Persist configuration as TOML using the official ``tomlkit`` library.

    ``tomlkit`` produces spec-compliant TOML with correct quoting, escaping of
    special characters, and proper handling of arrays and inline tables — none of
    which we had to invent.
    """
    path = path or default_config_path()
    path.parent.mkdir(parents=True, exist_ok=True)

    doc = tomlkit.document()
    doc.add("active_profile_id", cfg.active_profile_id or "")
    doc.add(
        tomlkit.comment("Spark agent configuration — edit with: spark config set <key> <value>")
    )
    doc.add(tomlkit.nl())

    doc.add("provider", _provider_table(cfg))
    doc.add("agent", _agent_table(cfg))
    doc.add("context", _context_table(cfg))
    doc.add("memory", _memory_table(cfg))
    # [[mcp.servers]]
    mcp = _mcp_servers_table(cfg)
    if mcp is not None:
        doc.add("mcp", mcp)
    # [[model_profiles]]
    profiles = _model_profiles_aot(cfg)
    if profiles is not None:
        doc.add("model_profiles", profiles)
    # [[hooks]]
    hooks = _hooks_aot(cfg)
    if hooks is not None:
        doc.add("hooks", hooks)
    # [plugins]
    doc.add("plugins", _plugins_table(cfg))
    # [[permission_rules]]
    rules = _permission_rules_aot(cfg)
    if rules is not None:
        doc.add("permission_rules", rules)
    # [replay]
    doc.add("replay", tomlkit.table().add("enabled", bool(cfg.replay.enabled)))
    # [updater]
    updater_table = tomlkit.table().add("mode", cfg.updater.mode)
    updater_table.add("channel", cfg.updater.channel)
    doc.add("updater", updater_table)
    # [[approval_profiles]] + active id（H4 审批/行为档案）
    ap = _approval_profiles_aot(cfg)
    if ap is not None:
        doc.add("approval_profiles", ap)
    doc.add("active_approval_profile_id", cfg.active_approval_profile_id or "")

    output = tomlkit.dumps(doc)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(output, encoding="utf-8")  # noqa: E501
    os.replace(tmp, path)
    _harden_permissions(path)
    return path


def _harden_permissions(f: Path) -> None:
    """收紧配置文件权限（内含 API Key / 访问令牌）。

    POSIX：chmod 600。Windows：chmod 只拨只读位、不限制其他账户读取，
    必须用 icacls 移除继承并只保留当前用户 SID。全部失败安全。
    """
    facade = importlib.import_module("spark.config")
    if facade.sys.platform == "win32":
        sid = facade._win_user_sid()
        if sid:
            try:
                completed = facade.run_bounded(
                    ["icacls", str(f), "/inheritance:r", "/grant:r", f"*{sid}:F"],
                    timeout=30,
                    creationflags=CREATE_NO_WINDOW,
                )
                if completed.returncode == 0:
                    return
            except OSError:
                pass
    try:
        facade.os.chmod(f, 0o600)
    except OSError:
        pass
