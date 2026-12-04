"""SparkWebState core methods."""

from __future__ import annotations

import importlib
import os
import secrets
import threading
import weakref
from collections import deque
from pathlib import Path
from typing import Any

from spark.config import (
    SparkConfig,
    default_home,
)
from spark.core.loop import AgentLoop
from spark.memory.service import MemoryService
from spark.memory.store import MemoryStore
from spark.sandbox import WorkdirSandbox
from spark.task_queue import TaskQueue
from spark.tools import bg as bg_tools
from spark.tools.mcp_bridge import McpBridge
from spark.web.accounts import AccountStore
from spark.web.state_base import (
    _ACTIVE_STATES,
    _ACTIVE_STATES_LOCK,
    SessionRuntime,
    WebApprover,
    WebQuestionBridge,
    logger,
)


class CoreMixin:
    """Extracted methods; behaviour unchanged."""

    def __init__(
        self,
        workdir: Path,
        cfg: SparkConfig,
        store: Any,
        *,
        public_url: str = "",
    ) -> None:
        self.workdir = workdir
        self.cfg = cfg
        self.store = store
        self.sandbox = WorkdirSandbox(workdir, cfg)
        # Set by build_web_server once the socket is bound. Route guards use
        # these values to distinguish a local UI from a public reverse proxy.
        self.web_host = "127.0.0.1"
        self.web_port = 0
        self.ui_dir: Path | None = None
        self.handler_class: Any = None
        # 首次打开工作区时播种内置 Skills/Commands，让设置页不是空白。
        # 只补缺失文件，失败不影响启动。
        from spark.builtin_content import ensure_workspace_defaults

        ensure_workspace_defaults(workdir, enable_plugins=True)
        self.session_id = ""
        self._runtimes: dict[str, SessionRuntime] = {}
        self._current_runtime: SessionRuntime | None = None
        # Public accounts: per-owner current session pointers. A single global
        # pointer would make two logged-in users switch each other's chat.
        self._owner_session: dict[str, str] = {}
        self.auth_enabled = os.environ.get("SPARK_AUTH_ENABLED", "").strip().lower() in {
            "1", "true", "yes", "on"
        }
        self.accounts: AccountStore | None = None
        if self.auth_enabled:
            self.accounts = AccountStore(Path(default_home()) / "auth.db")
            admin_user = os.environ.get("SPARK_ADMIN_USER", "admin").strip() or "admin"
            admin_password = os.environ.get("SPARK_ADMIN_PASSWORD", "")
            if admin_password and self.accounts.count_users() == 0:
                try:
                    self.accounts.ensure_admin(admin_user, admin_password)
                    logger.info("Spark bootstrap admin created: %s", admin_user)
                except Exception as exc:  # noqa: BLE001 - startup must surface a clear log
                    logger.error("Spark bootstrap admin failed: %s", exc)
            elif self.accounts.count_users() == 0:
                logger.error(
                    "SPARK_AUTH_ENABLED=1 but no users exist; set SPARK_ADMIN_USER and "
                    "SPARK_ADMIN_PASSWORD once to bootstrap an administrator."
                )
        self._fallback_turn_lock = threading.Lock()
        self._fallback_question_bridge = WebQuestionBridge()
        self._orphan_loop: AgentLoop | None = None
        self.settings_lock = threading.Lock()
        from spark.local_models import LocalModelManager

        self.local_models = LocalModelManager()
        self.mcp_bridge: McpBridge | None = None
        # 本进程内每次 boot_mcp 的耗时（毫秒），最多保留 50 个样本。
        # 冷启动的“跨进程 p95”由 scripts/mcp_cold_start.py 采样，不把
        # 进程内重启耗时冒充冷启动。
        self.mcp_boot_samples: deque[float] = deque(maxlen=50)
        self.control_token = secrets.token_urlsafe(32)
        from spark.web.remote import DevicePairing, RemoteAuditLog

        self.pairing = DevicePairing(path=Path(default_home()) / "devices.json")
        self.audit = RemoteAuditLog(Path(default_home()) / "remote-audit.jsonl")
        self.pairing.set_admin_expiry_listener(self._audit_admin_expiry)
        RemoteAccessManager = importlib.import_module("spark.web.remote_access").RemoteAccessManager
        self.remote_access = RemoteAccessManager(self)
        from spark.web.web_push import WebPushManager

        self.push = WebPushManager(Path(default_home()))

        if public_url:
            self.remote_access.set_public_url(public_url)
        #: Compatibility switch for pre-v1 SSE clients. Set
        #: ``SPARK_WEB_LEGACY=1`` to emit bare ``data:`` frames again while the
        #: rest of the server keeps the per-session runtime and replay API.
        self.legacy_sse = os.environ.get("SPARK_WEB_LEGACY", "").strip().lower() in {
            "1",
            "true",
            "yes",
        }
        self.test_probe_semaphore = threading.BoundedSemaphore(2)
        self.memory_store = MemoryStore(
            importlib.import_module("spark.web.server").default_home()
            / "memory.db",
            cfg.memory,
        )
        self.memory = MemoryService(self.memory_store, cfg)
        self.env_info = self._detect_env()
        bg_tools.attach_store(self.store)
        from spark.tools import goal as goal_tools

        goal_tools.attach_bridges(self.store, lambda: self.session_id)
        # 定时任务：调度器只判"到点了"，执行走 run_due_automations（由
        # 后台线程调，且与普通回合共用 turn_lock，保证不会和用户抢会话）。
        from spark.automations import AutomationScheduler

        self.automations = AutomationScheduler(self.store, on_due=self.run_due_automations)
        # 空闲任务队列：只在没有任何 runtime 忙碌时跑一条，进程崩溃后恢复 queued。
        self.queue = TaskQueue(
            self.store,
            runner=self._run_queued_task,
            is_busy=self._queue_is_busy,
            poll_sec=10.0,
            daily_limit=(getattr(self.cfg.agent, "queue_daily_limit", 0) or 0),
            daily_cost_usd=(getattr(self.cfg.agent, "queue_daily_cost_usd", 0.0) or 0.0),
            task_timeout_sec=(getattr(self.cfg.agent, "queue_task_timeout_sec", 0) or 0),
            workers=(getattr(self.cfg.agent, "queue_workers", 1) or 1),
        )
        self.boot_mcp()
        self.rebuild_loop(reuse_latest=True)
        # Register before starting the thread: if start() ever raises, the
        # teardown registry can still stop/close this instance.
        with _ACTIVE_STATES_LOCK:
            _ACTIVE_STATES.append(weakref.ref(self))
        self.automations.start()
        self.queue.start()


    @property
    def current_runtime(self) -> SessionRuntime | None:
        return self._current_runtime


    @property
    def loop(self) -> AgentLoop | None:
        runtime = self._current_runtime
        if runtime is not None:
            return runtime.loop
        return self._orphan_loop


    @loop.setter
    def loop(self, value: AgentLoop | None) -> None:
        runtime = self._current_runtime
        if runtime is not None:
            runtime.loop = value
        else:
            self._orphan_loop = value


    def _audit_admin_expiry(self, device: dict[str, Any]) -> None:
        """Record the automatic 30-minute downgrade; never raise into auth."""
        try:
            self.audit.record(
                str(device.get("id") or "device"),
                str(device.get("name") or "remote device"),
                "device.admin.expired",
                detail=f"scope device_admin expired · {device.get('id') or '-'}",
                source="device",
            )
        except Exception:  # noqa: BLE001 - audit must not break token validation
            logger.debug("device_admin expiry audit failed", exc_info=True)


    def authorize_token(self, token: str) -> str | None:
        """Return ``control``/``device`` for a valid token, else ``None``.

        Loopback callers never reach this method (the guard short-circuits), so
        it only protects non-local access.  Device tokens are scoped to the
        remote Web UI and expire independently of the break-glass control token.
        """
        if not token:
            return None
        if self.control_token and secrets.compare_digest(token, self.control_token):
            return "control"
        if self.pairing.verify(token) is not None:
            return "device"
        return None


    @property
    def approver(self) -> WebApprover | None:
        runtime = self._current_runtime
        return runtime.approver if runtime is not None else None


    @approver.setter
    def approver(self, value: WebApprover | None) -> None:
        runtime = self._current_runtime
        if runtime is not None:
            runtime.approver = value


    @property
    def question_bridge(self) -> WebQuestionBridge:
        runtime = self._current_runtime
        return runtime.question_bridge if runtime is not None else self._fallback_question_bridge


    @property
    def turn_lock(self) -> threading.Lock:
        runtime = self._current_runtime
        return runtime.turn_lock if runtime is not None else self._fallback_turn_lock


    @property
    def busy(self) -> bool:
        runtime = self._current_runtime
        return bool(runtime.busy) if runtime is not None else False


    @busy.setter
    def busy(self, value: bool) -> None:
        runtime = self._current_runtime
        if runtime is not None:
            runtime.busy = bool(value)


    def runtime_for(self, session_id: str | None = None) -> SessionRuntime | None:
        sid = str(session_id or self.session_id or "")
        if not sid:
            return None
        return self._runtimes.get(sid)


    def session_owned_by(self, session_id: str, owner_id: str) -> bool:
        row = self.store.get_session(str(session_id or "")) if session_id else None
        if not row or row.get("workdir") != str(self.workdir):
            return False
        owner = "admin" if str(owner_id or "admin") in {"", "admin", "local"} else str(owner_id)
        return str(row.get("owner_id") or "admin") == owner


    def owner_session_id(self, owner_id: str) -> str:
        """Return the current session for an account owner, creating one if needed.

        Admin and local control deliberately share the legacy ``session_id`` so
        the existing desktop workflow keeps working. Members get an isolated
        pointer and an isolated session row.
        """
        owner = str(owner_id or "admin")
        if owner in {"", "admin", "local"}:
            row = self.store.get_session(self.session_id) if self.session_id else None
            if not self.session_id or not row or str(row.get("owner_id") or "admin") != "admin":
                # Startup or an old pointer can leave self.session_id on the
                # most recent global row, which may belong to a member. Never
                # let the admin surface adopt a member-owned session.
                admin_rows = self.store.list_sessions(owner_id="admin")
                admin_rows = [
                    r for r in admin_rows if r["workdir"] == str(self.workdir)
                ]
                if admin_rows:
                    self.rebuild_loop(session_id=str(admin_rows[0]["id"]))
                else:
                    self.new_session_for("admin")
            return self.session_id
        sid = self._owner_session.get(owner, "")
        row = self.store.get_session(sid) if sid else None
        if row and row.get("owner_id") == owner and row.get("workdir") == str(self.workdir):
            return sid
        rows = self.store.list_sessions(owner_id=owner)
        if rows:
            sid = str(rows[0]["id"])
        else:
            sid = self.new_session_for(owner)
        self._owner_session[owner] = sid
        self._ensure_owner_runtime(sid, owner)
        return sid


    def runtime_for_account(
        self, owner_id: str, session_id: str | None = None
    ) -> SessionRuntime | None:
        """Resolve a runtime only when the account owns the requested session."""
        owner = str(owner_id or "admin")
        if session_id:
            if not self.session_owned_by(session_id, owner):
                return None
            return self._ensure_owner_runtime(str(session_id), owner)
        return self.current_runtime_for(owner)


    def current_runtime_for(self, owner_id: str) -> SessionRuntime | None:
        sid = self.owner_session_id(owner_id)
        if not sid:
            return None
        return self._ensure_owner_runtime(sid, owner_id)


    def _ensure_owner_runtime(self, session_id: str, owner_id: str) -> SessionRuntime | None:
        row = self.store.get_session(session_id)
        if not row or row.get("workdir") != str(self.workdir):
            return None
        runtime = self.get_runtime(session_id)
        if runtime is None:
            return None
        runtime.owner_id = str(owner_id or "admin")
        runtime.role = "admin" if runtime.owner_id in {"", "admin", "local"} else "member"
        if runtime.loop is None:
            if runtime.owner_id in {"", "admin", "local"}:
                self.rebuild_loop(session_id=session_id)
            else:
                self._prepare_runtime(runtime)
        return runtime

