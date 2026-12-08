"""AgentLoop mixin 的组合面声明。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    class LoopMixinSurface:
        """组合基类注入的属性/方法。只在类型检查时存在，运行期不产生任何符号。"""

        def _budget_exceeded(self, *args: Any, **kwargs: Any) -> Any: ...
        def _budget_state(self, *args: Any, **kwargs: Any) -> Any: ...
        def _charge_tokens(self, *args: Any, **kwargs: Any) -> Any: ...
        _compactor: Any
        def _context_view(self, *args: Any, **kwargs: Any) -> Any: ...
        _effort_override: Any
        _effort_reason: Any
        _extra_system_prompt: Any
        def _goal_block(self, *args: Any, **kwargs: Any) -> Any: ...
        def _maybe_compact(self, *args: Any, **kwargs: Any) -> Any: ...
        def _notify_safe(self, *args: Any, **kwargs: Any) -> Any: ...
        def _persist_usage(self, *args: Any, **kwargs: Any) -> Any: ...
        def _record_call(self, *args: Any, **kwargs: Any) -> Any: ...
        def _rehydrate_block(self, *args: Any, **kwargs: Any) -> Any: ...
        def _request_schemas(self, *args: Any, **kwargs: Any) -> Any: ...
        _stream_extra: Any
        _stream_supports_effort: Any
        def _tool_overhead(self, *args: Any, **kwargs: Any) -> Any: ...
        _turn_metrics: Any
        _turn_prompt: Any
        _turn_tokens: Any
        cancelled: Any
        cfg: Any
        history: Any
        provider: Any
        session_id: Any
        store: Any
        workdir: Any
else:
    class LoopMixinSurface:
        """运行期空占位：仅用作 mixin 的共同基类。"""
