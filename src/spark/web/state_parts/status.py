"""SparkWebState status methods."""

from __future__ import annotations

import uuid

from spark.capabilities import effective_context_limit
from spark.config import (
    ModelProfile,
    env_api_key,
    mask_secret,
    save_config,
)
from spark.core.context_budget import ContextBudget
from spark.mcp_metrics import summarize_latencies
from spark.providers.errors import provider_preflight
from spark.web.state_base import (
    _facade_attr,
    logger,
)
from spark.web.state_parts._surface import StateMixinSurface
from spark.web.utils import MCP_REDACTED_HEADER, probe_env, redact_mcp_headers


class StatusMixin(StateMixinSurface):
    """Extracted methods; behaviour unchanged."""

    def status(self, session_id: str | None = None) -> dict:
        sid = str(session_id or self.session_id or "")
        runtime = self.runtime_for(sid) if session_id else self._current_runtime
        loop = runtime.loop if runtime is not None else self.loop
        eff_cfg = getattr(loop, "cfg", self.cfg) if loop is not None else self.cfg
        # 凭据可来自配置或环境变量（SPARK_* / DEEPSEEK_API_KEY 等）：只读配置字段
        # 会把"环境变量供 key"的部署误显示成未配置。
        key = env_api_key(eff_cfg) or eff_cfg.provider.api_key or ""
        session_row = self.store.get_session(sid) or {}
        runtime_profile = str(getattr(eff_cfg, "active_profile_id", "") or "")
        session_profile = str(session_row.get("model_profile_id") or "")
        profile = next(
            (p for p in eff_cfg.model_profiles if p.id == runtime_profile), None
        )
        provider_live = loop.provider if loop is not None else None
        capabilities = eff_cfg.provider.capabilities
        budget = ContextBudget.from_cfg(eff_cfg)
        usage = {
            "used": 0,
            "limit": effective_context_limit(eff_cfg),
            "percent": 0.0,
            **budget.as_dict(),
            "segments": [],
            "dropped": [],
            "overflow": False,
        }
        plan: list[dict] = []
        if loop is not None:
            try:
                usage = loop._context_view()
            except Exception:
                # usage 查询失败时降级为 0
                logger.debug("查询 loop usage 失败", exc_info=True)
            plan = list(loop.registry.plan)
        session_tokens = self.store.session_token_usage(
            sid, model=eff_cfg.provider.model
        )
        session_cost_usd = session_tokens.get("cost_usd")
        cost_limit = float(getattr(self.cfg.agent, "max_session_cost_usd", 0) or 0)
        last_call = self.store.last_model_call(sid)
        live_call = getattr(loop, "_last_model_call", None) if loop is not None else None
        # Durable row supplies tokens/cost; live probe supplies the latest key
        # slot and a latency even when the row has not been written yet.
        receipt = dict(last_call or {})
        receipt.update(live_call or {})
        actual_model = str(
            receipt.get("actual_model")
            or receipt.get("model")
            or getattr(provider_live, "active_model", eff_cfg.provider.model)
        )
        fallback_from = (
            receipt.get("fallback_from")
            or getattr(provider_live, "fallback_from", None)
            or None
        )
        last_effort = (
            str(getattr(loop, "_turn_effort", "") or "") if loop is not None else ""
        ) or str(receipt.get("effort") or "")
        last_effort_reason = (
            str(getattr(loop, "_effort_reason", "") or "") if loop is not None else ""
        ) or str(receipt.get("effort_reason") or "")
        from spark import __version__ as app_version

        return {
            "version": app_version,
            "session_id": sid,
            "session_tokens": session_tokens,
            "session_cost": {
                "spent_usd": session_cost_usd,
                "budget_usd": cost_limit or None,
                "remaining_usd": (
                    round(max(0.0, cost_limit - float(session_cost_usd)), 6)
                    if cost_limit and isinstance(session_cost_usd, (int, float))
                    else None
                ),
                "by_model": self.store.session_usage_by_model(sid),
                "by_profile": self.store.session_usage_by_profile(sid),
            },
            "routing": self.cfg.routing_decision,
            "workdir": str(self.workdir),
            "sandbox_mode": self.cfg.agent.sandbox_mode,
            "display": {
                "show_thinking": self.cfg.agent.show_thinking,
                "show_tools": self.cfg.agent.show_tools,
                "show_plan": self.cfg.agent.show_plan,
                "show_context": self.cfg.agent.show_context,
                "show_keywords": self.cfg.agent.show_keywords,
                "show_notices": self.cfg.agent.show_notices,
            },
            "env": self.env_info,
            "model": eff_cfg.provider.model,
            # 实际在答的模型：主模型失败并成功回退时与 model 不同。
            "model_actual": actual_model,
            "model_fallback_from": fallback_from,
            "provider": eff_cfg.provider.name,
            "capabilities": capabilities.model_dump(),
            "model_runtime": {
                "profile_id": runtime_profile,
                "profile_name": profile.name if profile is not None else "",
                "configured_model": eff_cfg.provider.model,
                "actual_model": actual_model,
                "fallback_from": fallback_from,
                "capabilities": capabilities.model_dump(),
                "key_pool_size": sum(
                    1
                    for key in (getattr(provider_live, "_key_pool", []) or [])
                    if key
                ),
                "last_key_slot": int(
                    getattr(provider_live, "last_key_slot", 0) or 0
                ),
                "session_profile_id": session_profile,
                "session_profile_name": next(
                    (
                        p.name
                        for p in eff_cfg.model_profiles
                        if p.id == session_profile
                    ),
                    "",
                ),
                "profile_drift": bool(
                    session_profile and session_profile != runtime_profile
                ),
                "last_call": receipt,
                "last_call_persisted": last_call,
            },
            # 生效值，不是基线值：激活的审批档案会覆盖 agent.approval
            # （见 AgentLoop._approval_mode）。此前这里读基线，档案生效时
            # UI 会显示错误的审批模式。
            "approval": self._effective_approval(loop),
            "approval_base": self.cfg.agent.approval,
            "approval_mode": runtime.approval_mode if runtime is not None else "",
            "effort_base": self.cfg.agent.effort,
            "effort_mode": runtime.effort_override if runtime is not None else "",
            "last_effort": last_effort,
            "last_effort_reason": last_effort_reason,
            "base_url": eff_cfg.provider.base_url,
            "api_key_masked": mask_secret(key),
            "has_api_key": bool(key),
            "mcp_servers": [s.name for s in self.cfg.mcp_servers],
            "mcp_errors": list(self.mcp_bridge.errors) if self.mcp_bridge else [],
            "context": usage,
            "plan": plan,
            "last_error": self.store.get_session_error(sid),
            "model_status": self.model_status(loop),
            "lease": runtime.lease_snapshot() if runtime is not None else None,
            **self._demo_flags(key, loop, eff_cfg),
        }


    def model_preflight(self, loop=None):
        """Return a structured config issue, or None when a real turn can start."""
        loop = loop or self.loop
        live = loop.provider if loop is not None else None
        cfg = getattr(loop, "cfg", self.cfg) if loop is not None else self.cfg
        return provider_preflight(cfg, live)


    def model_status(self, loop=None) -> dict:
        issue = self.model_preflight(loop)
        if issue is None:
            return {"ready": True, "issue": None}
        return {"ready": False, "issue": issue.to_dict()}


    def _demo_flags(self, key: str, loop=None, cfg=None) -> dict:
        """``demo_mode`` 只代表用户显式选择的 Mock 展示模式。

        缺 Key、模型没下载、端点连不上都是真实配置错误，交给
        ``model_status`` 如实呈现；绝不把错误伪装成“演示模式”，也不让
        Mock 在真实配置下顶班。
        """
        provider_name = str((cfg or self.cfg).provider.name)
        loop = loop or self.loop
        live = loop.provider if loop is not None else None
        is_mock = live is not None and live.__class__.__name__ == "MockProvider"
        if provider_name == "mock":
            return {
                "demo_mode": True,
                "demo_reason": "Mock 展示模式：回复由脚本生成，未连接真实模型",
            }
        if is_mock:
            # 配置与运行实例不一致属于异常，不是演示。
            return {
                "demo_mode": False,
                "demo_reason": "配置指向真实模型，但运行实例是 Mock；请退出演示或重新保存配置",
            }
        return {"demo_mode": False, "demo_reason": ""}


    def ensure_default_profile(self) -> None:
        with self.settings_lock:
            if self.cfg.model_profiles:
                return
            if not self.cfg.provider.model:
                return
            self.cfg.model_profiles = [
                ModelProfile(
                    id=uuid.uuid4().hex[:8],
                    name=self.cfg.provider.model,
                    provider=self.cfg.provider.name,
                    base_url=self.cfg.provider.base_url,
                    model=self.cfg.provider.model,
                    api_key=self.cfg.provider.api_key or "",
                    api_key_env=self.cfg.provider.api_key_env,
                    api_keys=self.cfg.provider.api_keys.copy(),
                    fallback_models=self.cfg.provider.fallback_models.copy(),
                    small_model=self.cfg.provider.small_model,
                    capabilities=self.cfg.provider.capabilities.model_copy(deep=True),
                )
            ]
            self.cfg.active_profile_id = self.cfg.model_profiles[0].id
            _facade_attr("save_config", save_config)(self.cfg)


    def full_config(self) -> dict:
        bridge = self.mcp_bridge
        bridge_servers = getattr(bridge, "servers", {}) if bridge else {}
        # Tests and older embedders may provide a lighter bridge facade that
        # only has servers/errors; runtime counters are optional then.
        snapshot = getattr(bridge, "runtime_snapshot", None) if bridge else None
        mcp_runtime = snapshot() if callable(snapshot) else {}
        return {
            "workdir": str(self.workdir),
            "provider": {
                "name": self.cfg.provider.name,
                "base_url": self.cfg.provider.base_url,
                "model": self.cfg.provider.model,
                "api_key_env": self.cfg.provider.api_key_env,
                "api_key_masked": mask_secret(self.cfg.provider.api_key or ""),
                "has_api_key": bool(self.cfg.provider.api_key),
                # 供应商韧性：凭据池按掩码回显，重新提交即整体替换
                "api_keys": [mask_secret(k) for k in self.cfg.provider.api_keys],
                "api_keys_count": len(self.cfg.provider.api_keys),
                "fallback_models": list(self.cfg.provider.fallback_models),
                "small_model": self.cfg.provider.small_model,
                "inline_model": self.cfg.provider.inline_model,
                "capabilities": self.cfg.provider.capabilities.model_dump(),
            },
            "agent": {
                # 基线值（设置表单编辑的就是它）；生效值见 effective_approval，
                # 两者不同说明有审批档案在覆盖。
                "approval": self.cfg.agent.approval,
                "effective_approval": self._effective_approval(),
                "sandbox_mode": self.cfg.agent.sandbox_mode,
                "protected_paths": list(self.cfg.agent.protected_paths),
                "shell_timeout_sec": self.cfg.agent.shell_timeout_sec,
                "max_tool_rounds": self.cfg.agent.max_tool_rounds,
                "tool_preset": self.cfg.agent.tool_preset,
                "max_repeat_calls": self.cfg.agent.max_repeat_calls,
                "max_turn_tokens": self.cfg.agent.max_turn_tokens,
                "max_session_cost_usd": self.cfg.agent.max_session_cost_usd,
                "goal_auto_turns": self.cfg.agent.goal_auto_turns,
                "queue_daily_limit": self.cfg.agent.queue_daily_limit,
                "queue_daily_cost_usd": self.cfg.agent.queue_daily_cost_usd,
                "queue_workers": self.cfg.agent.queue_workers,
                "queue_task_timeout_sec": self.cfg.agent.queue_task_timeout_sec,
                "max_output_chars": self.cfg.agent.max_output_chars,
                "effort": self.cfg.agent.effort,
                "browser_engine": self.cfg.agent.browser_engine,
                "browser_profile": self.cfg.agent.browser_profile,
                "browser_cdp_endpoint": self.cfg.agent.browser_cdp_endpoint,
                "browser_headless": self.cfg.agent.browser_headless,
                "browser_site_rules": list(self.cfg.agent.browser_site_rules),
                "system_prompt": self.cfg.agent.system_prompt,
                # 安全相关开关：只回显，写入仍走 /api/settings 的 agent 节。
                "auto_review": self.cfg.agent.auto_review,
                "network_access": self.cfg.agent.network_access,
                "format_on_write": self.cfg.agent.format_on_write,
                "extra_dirs": list(self.cfg.agent.extra_dirs),
                "show_thinking": self.cfg.agent.show_thinking,
                "show_tools": self.cfg.agent.show_tools,
                "show_plan": self.cfg.agent.show_plan,
                "show_context": self.cfg.agent.show_context,
                "show_keywords": self.cfg.agent.show_keywords,
                "show_notices": self.cfg.agent.show_notices,
            },
            "context": {
                "agents_md": self.cfg.context.agents_md,
                "max_fragment_chars": self.cfg.context.max_fragment_chars,
                "history_budget_chars": self.cfg.context.history_budget_chars,
                "max_context_tokens": self.cfg.context.max_context_tokens,
                "compact_threshold": self.cfg.context.compact_threshold,
                "keep_recent_messages": self.cfg.context.keep_recent_messages,
                # The Project tab edits these; without them in the response the
                # inputs read undefined and the toggle silently never persisted.
                "repo_map_enabled": self.cfg.context.repo_map_enabled,
                "repo_map_max_chars": self.cfg.context.repo_map_max_chars,
                # 知识库页可改；此前只在 /api/knowledge 局部暴露，设置保存后回读
                # 拿不到值，刷新即显示默认。
                "knowledge_enabled": self.cfg.context.knowledge_enabled,
                "knowledge_top_k": self.cfg.context.knowledge_top_k,
                "knowledge_max_chars": self.cfg.context.knowledge_max_chars,
            },
            "memory": {
                "enabled": self.cfg.memory.enabled,
                "top_k": self.cfg.memory.top_k,
                "capacity": self.cfg.memory.capacity,
                "retention_days": self.cfg.memory.retention_days,
                "embedding_model": self.cfg.memory.embedding_model,
                "auto_extract": self.cfg.memory.auto_extract,
                "procedure_enabled": self.cfg.memory.procedure_enabled,
                # 嵌入/重排：密钥只回掩码，明文永不离开后端。
                "embedding_enabled": self.cfg.memory.embedding_enabled,
                "embedding_base_url": self.cfg.memory.embedding_base_url,
                "embedding_api_key_masked": mask_secret(self.cfg.memory.embedding_api_key),
                "has_embedding_api_key": bool(self.cfg.memory.embedding_api_key),
                "rerank_model": self.cfg.memory.rerank_model,
            },
            "replay": {"enabled": bool(self.cfg.replay.enabled)},
            "updater": {"mode": self.cfg.updater.mode},
            # 只读：写路径尚未开放（见 docs/API.md「permission_rules /
            # approval_profiles 写接口设计」），先把现状如实回显给 UI。
            "permission_rules": [
                {"action": rule.action, "resource": rule.resource, "tool": rule.tool}
                for rule in self.cfg.permission_rules
            ],
            "approval_profiles": [
                {
                    "id": profile.id,
                    "name": profile.name,
                    "approval": profile.approval,
                    "tools": list(profile.tools),
                    "system_prompt": profile.system_prompt,
                    "model_profile_id": profile.model_profile_id,
                }
                for profile in self.cfg.approval_profiles
            ],
            "active_approval_profile_id": self.cfg.active_approval_profile_id,
            "env_probe": probe_env(),
            "mcp_servers": [
                {
                    "name": s.name,
                    "command": s.command,
                    "args": s.args,
                    "env": {name: MCP_REDACTED_HEADER for name in s.env},
                    "readonly_tools": s.readonly_tools,
                    "transport": s.transport,
                    "allowed_tools": list(s.allowed_tools),
                    "http": (
                        {
                            "url": s.http.url,
                            "headers": redact_mcp_headers(dict(s.http.headers)),
                            "timeout_sec": s.http.timeout_sec,
                        }
                        if s.http
                        else None
                    ),
                }
                for s in self.cfg.mcp_servers
            ],
            "mcp_errors": list(self.mcp_bridge.errors) if self.mcp_bridge else [],
            # 本进程 MCP 启动耗时；空配置时 samples=0，前端隐藏该行。
            "mcp_boot": summarize_latencies(list(self.mcp_boot_samples)),
            # Per-server startup state so the settings page can show which
            # configured servers are actually live, instead of only a count.
            "mcp_status": [
                {
                    "name": server.name,
                    "connected": server.name in bridge_servers,
                    "tools": len(getattr(bridge_servers.get(server.name), "tools", [])),
                    "runtime": (
                        mcp_runtime.get(server.name, {}) if isinstance(mcp_runtime, dict) else {}
                    ),
                }
                for server in self.cfg.mcp_servers
            ],
            "hooks": [
                {
                    "event": h.event,
                    "command": h.command,
                    "args": list(h.args),
                    "name": h.name,
                    "timeout_sec": h.timeout_sec,
                    # 回传 on_deny，否则 UI 保存时会把 warn 重置为 block。
                    "on_deny": h.on_deny,
                }
                for h in self.cfg.hooks
            ],
        }

