"""sqlite store mixin 的组合面声明（_conn/_lock 等由 SessionStore 注入）。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    class StoreMixinSurface:
        """组合基类注入的属性/方法。只在类型检查时存在，运行期不产生任何符号。"""

        _conn: Any
        def _fts_sync_message(self, *args: Any, **kwargs: Any) -> Any: ...
        def _fts_sync_title(self, *args: Any, **kwargs: Any) -> Any: ...
        _lock: Any
        db_path: Any
        def get_session(self, *args: Any, **kwargs: Any) -> Any: ...
        def load_messages(self, *args: Any, **kwargs: Any) -> Any: ...
else:
    class StoreMixinSurface:
        """运行期空占位：仅用作 mixin 的共同基类。"""
