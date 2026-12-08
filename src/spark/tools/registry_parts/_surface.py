"""ToolRegistry mixin 的组合面声明。

`ToolRegistry` 由 ``base/schemas/handlers`` 三个 mixin 拼成，mypy 独立检查
每个 mixin 时看不到兄弟 mixin 的属性与方法。这里用 ``TYPE_CHECKING`` 声明
一份共享面：只在类型检查时存在，运行期不产生任何符号。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    class RegistryMixinSurface:
        ctx: Any
        tool_allowlist: Any
        disabled_tools: Any
        lsp_manager: Any
        _disabled_tools: Any
        _extra_schemas: Any
        _plugin_schemas: Any
        _schema_revision: Any
        _schema_cache: Any
        _schema_cache_key: Any
        _budget_schema_cache: Any
        _budget_schema_cache_key: Any
else:
    class RegistryMixinSurface:
        """运行期空占位。"""
