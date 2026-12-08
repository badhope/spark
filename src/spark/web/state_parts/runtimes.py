"""SparkWebState runtimes methods."""

from __future__ import annotations

import time
from pathlib import Path

from spark.asyncutil import run_coroutine_sync
from spark.config import activate_model_profile
from spark.core.loop import AgentLoop
from spark.providers.factory import create_provider
from spark.tools.mcp_bridge import McpBridge
from spark.tools.registry import ToolContext, ToolRegistry
from spark.web.state_base import (
    _ACTIVE_STATES,
    _ACTIVE_STATES_LOCK,
    MEMBER_SYSTEM_PROMPT,
    SessionRuntime,
    WebApprover,
    _facade_attr,
    logger,
)
from spark.web.state_parts._surface import StateMixinSurface


class RuntimesMixin(StateMixinSurface):
    """Extracted methods; behaviour unchanged."""

    def new_session_for(self, owner_id: str, title: str = "untitled") -> str:
        """Create a session owned by ``owner_id`` and make it current for that owner."""
        owner = str(owner_id or "admin")
        sid = self.store.create_session(
            self.workdir,
            self.cfg.provider.model,
            title=title,
            owner_id=owner,
            model_profile_id=self.cfg.active_profile_id,
        )
        runtime = self.get_runtime(sid)
        if runtime is not None:
            runtime.owner_id = owner
            runtime.role = "admin" if owner in {"", "admin", "local"} else "member"
            runtime.model_profile_id = self.cfg.active_profile_id
        if owner in {"", "admin", "local"}:
            self._owner_session[owner] = sid
            self.switch_session(sid)
        else:
            self._owner_session[owner] = sid
            self._ensure_owner_runtime(sid, owner)
        return sid


    def switch_session_for(self, owner_id: str, session_id: str) -> bool:
        owner = str(owner_id or "admin")
        row = self.store.get_session(session_id) if session_id else None
        if not row or row.get("workdir") != str(self.workdir):
            return False
        if row.get("owner_id") != ("admin" if owner in {"", "admin", "local"} else owner):
            return False
        if owner in {"", "admin", "local"}:
            return self.switch_session(session_id)
        self._owner_session[owner] = session_id
        self._ensure_owner_runtime(session_id, owner)
        return True


    def get_runtime(self, session_id: str, *, create: bool = True) -> SessionRuntime | None:
        sid = str(session_id or "").strip()
        if not sid:
            return None
        runtime = self._runtimes.get(sid)
        if runtime is not None and not runtime.meta_loaded:
            row = self.store.get_session(sid)
            if row:
                runtime.model_profile_id = str(row.get("model_profile_id") or "")
                runtime.approval_mode = str(row.get("approval_mode") or "")
                runtime.effort_override = str(row.get("effort_override") or "")
            runtime.meta_loaded = True
        if runtime is None and create:
            runtime = SessionRuntime(session_id=sid)
            row = self.store.get_session(sid)
            if row:
                runtime.model_profile_id = str(row.get("model_profile_id") or "")
                runtime.approval_mode = str(row.get("approval_mode") or "")
                runtime.effort_override = str(row.get("effort_override") or "")
            runtime.meta_loaded = True
            self._runtimes[sid] = runtime
        return runtime


    def switch_session(self, session_id: str) -> bool:
        """Switch the current pointer without stopping the outgoing session.

        Returns False when the session is unknown. The old runtime stays in the
        registry and any in-flight stream keeps using its own loop/approver.
        """
        sid = str(session_id or "").strip()
        row = self.store.get_session(sid) if sid else None
        if not row or row.get("workdir") != str(self.workdir):
            return False
        if str(row.get("owner_id") or "admin") != "admin":
            # The legacy global pointer is the admin surface; a member session
            # must never become the current admin session.
            return False
        previous = self.session_id
        runtime = self.get_runtime(sid)
        if runtime is None:
            return False
        if runtime.loop is None:
            self.rebuild_loop(session_id=sid)
            return True
        # A bound session whose loop still carries another profile must be
        # rebuilt before it becomes current. Never do that while it streams.
        bound = str(runtime.model_profile_id or "")
        live = str(getattr(runtime.loop.cfg, "active_profile_id", "") or "")
        if bound and bound != live and not runtime.busy:
            self._prepare_runtime(runtime)
        self._current_runtime = runtime
        self.session_id = sid
        if previous and previous != sid:
            self._notify_hook("session_switch", {"from": previous, "to": sid})
        return True


    def drop_runtime(self, session_id: str) -> None:
        sid = str(session_id or "").strip()
        runtime = self._runtimes.pop(sid, None)
        if runtime is not None and self._current_runtime is runtime:
            self._current_runtime = None
            self.session_id = ""


    def pending_for(self, session_id: str) -> dict:
        runtime = self.runtime_for(session_id)
        if runtime is None:
            return {
                "session_id": session_id,
                "approval": None,
                "question": None,
                "busy": False,
                "last_seq": 0,
            }
        approval = runtime.approver.pending_payload() if runtime.approver else None
        question = runtime.question_bridge.pending_payload()
        return {
            "session_id": runtime.session_id,
            "approval": approval,
            "question": question,
            "busy": bool(runtime.busy),
            "last_seq": runtime.next_seq_start(),
        }


    def events_for(self, session_id: str, after_seq: int = 0) -> dict:
        runtime = self.runtime_for(session_id)
        if runtime is None:
            return {
                "session_id": session_id,
                "events": [],
                "reset_required": False,
                "last_seq": 0,
            }
        events, reset = runtime.events_after(after_seq)
        last_seq = int(events[-1].get("seq") or 0) if events else int(
            (runtime.events[-1].get("seq") or 0) if runtime.events else 0
        )
        return {
            "session_id": runtime.session_id,
            "events": events,
            "reset_required": reset,
            "last_seq": last_seq,
        }


    def close(self) -> None:
        """Stop background workers and release owned native resources.

        Idempotent: tests and ``serve_web`` may both call it. The SessionStore is
        owned by the caller and is intentionally left open; the caller decides
        when to close it.
        """
        try:
            self.remote_access.close()
        except Exception:  # pragma: no cover - teardown must not raise
            logger.debug("remote access close failed", exc_info=True)
        try:
            self.automations.stop()
        except Exception:  # pragma: no cover - teardown must not raise
            logger.debug("automation scheduler stop failed", exc_info=True)
        try:
            self.queue.stop()
        except Exception:  # pragma: no cover - teardown must not raise
            logger.debug("task queue stop failed", exc_info=True)

        bridge = self.mcp_bridge
        self.mcp_bridge = None
        if bridge is not None:
            try:
                run_coroutine_sync(bridge.close())
            except Exception:  # pragma: no cover - teardown must not raise
                logger.debug("MCP bridge close failed", exc_info=True)

        try:
            self.memory_store.close()
        except Exception:  # pragma: no cover - teardown must not raise
            logger.debug("memory store close failed", exc_info=True)

        # Language servers are child processes. Close every registry owned by
        # this web state so a reload/teardown cannot orphan them.
        loops = [runtime.loop for runtime in self._runtimes.values()]
        if self._orphan_loop is not None:
            loops.append(self._orphan_loop)
        for loop in loops:
            registry = getattr(loop, "registry", None) if loop is not None else None
            close = getattr(registry, "close", None)
            if callable(close):
                try:
                    close()
                except Exception:  # pragma: no cover - teardown must not raise
                    logger.debug("tool registry close failed", exc_info=True)


    @classmethod
    def close_all(cls) -> None:
        """Close every live state created in this process (used by tests)."""
        with _ACTIVE_STATES_LOCK:
            refs = list(_ACTIVE_STATES)
            _ACTIVE_STATES.clear()
        for ref in refs:
            state = ref()
            if state is not None:
                state.close()


    @staticmethod
    def _detect_env() -> dict:
        from spark.tools.shell import detect_env

        try:
            return detect_env(Path.cwd())
        except Exception:
            # 环境检测失败不影响状态页
            logger.debug("环境检测失败，返回空字典", exc_info=True)
            return {}


    def boot_mcp(self) -> list[str]:
        if self.mcp_bridge is not None:
            run_coroutine_sync(self.mcp_bridge.close())
            self.mcp_bridge = None
        if not self.cfg.mcp_servers:
            return []
        started = time.perf_counter()
        bridge = _facade_attr("McpBridge", McpBridge)()
        dummy = ToolRegistry(ToolContext(sandbox=self.sandbox, config=self.cfg))
        try:
            run_coroutine_sync(bridge.start(self.cfg.mcp_servers, dummy))
        finally:
            # 启动失败也可能耗时很长；把失败样本一并留下，才能在设置页看到
            # "这个 server 一启动就拖 15 秒"而不是只看到一条错误。
            self.mcp_boot_samples.append((time.perf_counter() - started) * 1000.0)
        self.mcp_bridge = bridge
        return list(bridge.errors)


    def prepare_mcp(self, servers: list) -> McpBridge | None:
        if not servers:
            return None
        bridge = _facade_attr("McpBridge", McpBridge)()
        try:
            registry = ToolRegistry(ToolContext(sandbox=self.sandbox, config=self.cfg))
            run_coroutine_sync(bridge.start(servers, registry))
            if bridge.startup_errors:
                raise RuntimeError("MCP server startup failed")
            return bridge
        except BaseException:  # aqg: top-level boundary — cleanup then re-raise
            try:
                run_coroutine_sync(bridge.close())
            except Exception:  # aqg: top-level boundary — cleanup must not mask the original
                logger.warning("Failed to close candidate MCP bridge", exc_info=True)
            raise


    def _ensure_checkpointer(self):
        """One persistent turn checkpointer per process (A10 crash recovery).

        Turns run on the process-wide runtime loop, so a single aiosqlite
        connection can outlive a turn and survive a restart: approvals pending
        at crash time are listed from ``$SPARK_HOME/checkpoints.db`` and can be
        resumed. Falls back to in-memory state when the durable store fails.
        """
        from spark.core.turn_store import persistent_checkpointer

        return persistent_checkpointer()


    def _notify_hook(self, event: str, payload: dict) -> None:
        """Best-effort lifecycle notification (never breaks the request)."""
        try:
            loop = self.loop
            if loop is not None:
                loop._notify_safe(event, payload)
        except Exception:
            logger.debug("hook notify failed: %s", event, exc_info=True)


    def _prepare_runtime(self, runtime: SessionRuntime) -> None:
        """Build a loop for one runtime without touching the current pointer.

        Used by ``rebuild_loop`` (which then selects it) and by the isolated
        session API used by IDE clients (which must not steal the Web UI's
        current session while the user is chatting in both surfaces).
        """
        runtime.loop = self._build_loop(runtime)
        # The approver is per-session: a background stream must keep its own
        # approval rendezvous after switching away. Resolve the *effective*
        # mode after the loop applied its profile/session override, so a
        # full-auto baseline cannot silently disable an approval-required
        # session (and vice versa).
        effective = self._effective_approval(runtime.loop)
        if effective == "full-auto":
            runtime.approver = None
            runtime.loop.approver = None
        elif runtime.approver is None:
            runtime.approver = WebApprover()
            runtime.loop.approver = runtime.approver


    def ensure_runtime(self, session_id: str) -> SessionRuntime | None:
        """Return a runtime with a live loop, creating it without switching."""
        sid = str(session_id or "").strip()
        if not sid:
            return None
        runtime = self.get_runtime(sid)
        if runtime is None:
            return None
        if runtime.loop is None:
            self._prepare_runtime(runtime)
        return runtime


    def rebuild_loop(
        self, session_id: str | None = None, reuse_latest: bool = False
    ) -> None:
        previous_session = getattr(self, "session_id", "")
        if session_id is None and reuse_latest:
            latest = next(
                (
                    row
                    for row in self.store.list_sessions(owner_id="admin")
                    if row["workdir"] == str(self.workdir)
                ),
                None,
            )
            session_id = latest["id"] if latest else None
        if session_id is None:
            session_id = self.store.create_session(
                self.workdir,
                self.cfg.provider.model,
                title="untitled",
                model_profile_id=self.cfg.active_profile_id,
            )
        runtime = self.get_runtime(session_id)
        if runtime is None:  # pragma: no cover - get_runtime(create=True) always returns
            return

        self._prepare_runtime(runtime)
        self._current_runtime = runtime
        self.session_id = session_id
        if previous_session and previous_session != session_id:
            self._notify_hook(
                "session_switch",
                {"from": previous_session, "to": session_id},
            )


    def _loop_cfg_for_runtime(self, runtime: SessionRuntime):
        """Resolve the config a runtime must run with.

        The current session keeps the live global config (so settings changes
        apply immediately). A session bound to another profile gets a private
        snapshot, which is what makes per-session binding real rather than a
        display-only label.
        """
        member = runtime.role == "member"
        profile_id = str(runtime.model_profile_id or "")
        snapshot = member or (profile_id and profile_id != self.cfg.active_profile_id)
        loop_cfg = self.cfg.model_copy(deep=True) if snapshot else self.cfg
        if profile_id:
            profile = next(
                (p for p in loop_cfg.model_profiles if p.id == profile_id), None
            )
            if profile is not None:
                activate_model_profile(loop_cfg, profile)
        return loop_cfg


    def _build_loop(self, runtime: SessionRuntime) -> AgentLoop:
        """Build a loop bound to one runtime (no current-pointer side effects)."""
        member = runtime.role == "member"
        loop_cfg = self._loop_cfg_for_runtime(runtime)
        if member:
            loop_cfg.agent.system_prompt = MEMBER_SYSTEM_PROMPT
            loop_cfg.agent.chat_only = True
        tool_ctx = ToolContext(sandbox=self.sandbox, config=loop_cfg)
        tool_ctx.question_asker = runtime.question_bridge.ask
        registry = ToolRegistry(tool_ctx)
        if not member and self.mcp_bridge is not None:
            self.mcp_bridge.register_into(registry)
            tool_ctx.mcp_call = self.mcp_bridge.call
            tool_ctx.mcp_bridge = self.mcp_bridge
        provider = _facade_attr("create_provider", create_provider)(loop_cfg)
        if not member and self.mcp_bridge is not None:
            # P2：server 反向 sampling 以当前 Provider 为大脑
            self.mcp_bridge.set_sampling_handler(provider)
        if member:
            # An empty allowlist is meaningful: the model sees no tool schemas
            # and every execute() call is denied. Keep it as a set, not None.
            registry.tool_allowlist = set()
        loop = AgentLoop(
            workdir=self.workdir,
            cfg=loop_cfg,
            provider=provider,
            registry=registry,
            store=self.store,
            session_id=runtime.session_id,
            approver=runtime.approver,
            memory=None if member else self.memory,
            checkpointer=self._ensure_checkpointer(),
        )
        if member:
            # AgentLoop.__init__ applies the configured preset; set the empty
            # allowlist *after* construction so the chat-only surface wins.
            loop.registry.tool_allowlist = set()
        if runtime.approval_mode:
            # Explicit session choice wins over the active approval profile.
            loop._approval_override = runtime.approval_mode
        if runtime.effort_override:
            loop._effort_override = runtime.effort_override
        return loop


    def _effective_approval(self, loop=None) -> str:
        """当前真正生效的审批模式（审批档案可覆盖基线）。

        与 :meth:`AgentLoop._approval_mode` 同一语义；loop 未就绪时回落到配置基线。
        """
        loop = loop or self.loop
        override = getattr(loop, "_approval_override", None) if loop is not None else None
        return str(override or self.cfg.agent.approval)

