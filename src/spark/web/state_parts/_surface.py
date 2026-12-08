"""Web 状态 mixin 的组合面声明（mypy 独立检查 mixin 时看不到兄弟 mixin 的成员）。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    class StateMixinSurface:
        """组合基类注入的属性/方法。只在类型检查时存在，运行期不产生任何符号。"""

        def _build_loop(self, *args: Any, **kwargs: Any) -> Any: ...
        _current_runtime: Any
        def _detect_env(self, *args: Any, **kwargs: Any) -> Any: ...
        def _effective_approval(self, *args: Any, **kwargs: Any) -> Any: ...
        def _ensure_owner_runtime(self, *args: Any, **kwargs: Any) -> Any: ...
        _orphan_loop: Any
        _owner_session: Any
        def _prepare_runtime(self, *args: Any, **kwargs: Any) -> Any: ...
        _queue_is_busy: Any
        _run_queued_task: Any
        _runtimes: Any
        automations: Any
        def boot_mcp(self, *args: Any, **kwargs: Any) -> Any: ...
        cfg: Any
        def drop_runtime(self, *args: Any, **kwargs: Any) -> Any: ...
        env_info: Any
        def get_runtime(self, *args: Any, **kwargs: Any) -> Any: ...
        loop: Any
        mcp_boot_samples: Any
        mcp_bridge: Any
        memory: Any
        memory_store: Any
        def new_session_for(self, *args: Any, **kwargs: Any) -> Any: ...
        queue: Any
        def rebuild_loop(self, *args: Any, **kwargs: Any) -> Any: ...
        remote_access: Any
        run_due_automations: Any
        def runtime_for(self, *args: Any, **kwargs: Any) -> Any: ...
        sandbox: Any
        session_id: Any
        settings_lock: Any
        store: Any
        workdir: Any
else:
    class StateMixinSurface:
        """运行期空占位：仅用作 mixin 的共同基类。"""
