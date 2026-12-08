"""ToolRegistry core methods."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from spark.lsp.manager import LSPManager
from spark.models import ToolCall, ToolResult
from spark.tools.registry_base import (
    CODING_TOOL_ALLOWLIST,
    MCP_PREFIX,
    ToolContext,
)
from spark.tools.validation import argument_size_error, validate_arguments


class CoreMixin:
    # 由 ToolRegistry 在 __init__ 注入；声明给 mypy 看。
    schemas: Any
    """Registry registration, preset and validation methods."""

    def __init__(self, ctx: ToolContext) -> None:
        self.ctx = ctx
        self._extra_schemas: list[dict[str, Any]] = []
        self._plugin_schemas: list[dict[str, Any]] = []
        self._plugin_handlers: dict[str, Callable[[dict[str, Any]], ToolResult]] = {}
        self._schema_revision = 0
        self.readonly_mcp: set[str] = set()
        self.plan: list[dict[str, Any]] = []
        self._registered_scopes: dict[str, set[str]] = {}
        # P1-4: 声明式子代理的工具白名单（None = 全部工具，行为不变）
        self._tool_allowlist: set[str] | None = None
        self._preset_allowlist_active = False
        # 单轮禁用集（如输入框"联网搜索"关闭时移除 web_search/web_fetch）。
        # 与 allowlist 分开：这是「这一轮不给」，不是「这个 agent 永远不给」，
        # 下一轮由调用方清空，不需要重建 loop。
        self._disabled_tools: set[str] = set()
        # dispatch 表与实例生命周期一致（仅映射静态内置处理器），缓存避免每轮重建
        self._dispatch_cache: dict[str, Callable] | None = None
        # schema 列表每轮都会进模型与校验器；只随 revision/allowlist/disabled 变化重建
        self._schema_cache_key: tuple[Any, ...] | None = None
        self._schema_cache: list[dict[str, Any]] | None = None
        # Budget-filtered view cache: (schema cache key, max token budget).
        self._budget_schema_cache_key: tuple[Any, ...] | None = None
        self._budget_schema_cache: list[dict[str, Any]] | None = None
        # LSP is lazy: constructing a manager costs nothing, and the first
        # language-server tool call starts/approves the child process.
        self.lsp_manager = LSPManager(ctx.sandbox.root)


    @property
    def tool_allowlist(self) -> set[str] | None:
        return self._tool_allowlist


    @tool_allowlist.setter
    def tool_allowlist(self, value: set[str] | None) -> None:
        # Approval profiles and subagents set this after __init__; bumping the
        # revision keeps both the schema cache and request-schema budget cache
        # from serving a stale surface.
        self._tool_allowlist = None if value is None else set(value)
        self._schema_revision += 1


    @property
    def disabled_tools(self) -> set[str]:
        return self._disabled_tools


    @disabled_tools.setter
    def disabled_tools(self, value: set[str]) -> None:
        # Bump the revision so the context meter recounts tool-schema overhead;
        # otherwise closing the web switch leaves the estimated prompt size stale.
        self._disabled_tools = set(value)
        self._schema_revision += 1


    def apply_tool_preset(self, name: str) -> None:
        """Apply a named tool surface without overriding an explicit allowlist."""
        if name == "coding":
            if self.tool_allowlist is None or self._preset_allowlist_active:
                self.tool_allowlist = set(CODING_TOOL_ALLOWLIST)
                self._preset_allowlist_active = True
            return
        if name == "full":
            if self._preset_allowlist_active:
                self.tool_allowlist = None
                self._preset_allowlist_active = False
            return
        raise ValueError(f"unknown tool preset: {name}")


    @property
    def schema_revision(self) -> int:
        return self._schema_revision


    def register_scope(self, scope_id: str, schemas: list[dict[str, Any]]) -> None:
        """Register multiple schemas under *scope_id*; replaces previous registration."""
        if scope_id in self._registered_scopes:
            self.unregister_scope(scope_id)
        names: set[str] = set()
        for schema in schemas:
            name = schema.get("function", {}).get("name", "")
            if not name:
                continue
            self._extra_schemas.append(schema)
            names.add(name)
        self._registered_scopes[scope_id] = names
        self._schema_revision += 1


    def register_plugin_tools(
        self,
        schemas: list[dict[str, Any]],
        handlers: dict[str, Callable[[dict[str, Any]], ToolResult]],
    ) -> None:
        """Install plugin tool schemas/handlers; replaces a previous set."""
        self._plugin_schemas = list(schemas)
        self._plugin_handlers = dict(handlers)
        self._schema_revision += 1


    def unregister_scope(self, scope_id: str) -> None:
        """Remove every schema/name registered under *scope_id*."""
        names = self._registered_scopes.pop(scope_id, None)
        if names is None:
            return
        self._extra_schemas = [
            s for s in self._extra_schemas
            if s.get("function", {}).get("name", "") not in names
        ]
        self.readonly_mcp -= names
        self._schema_revision += 1


    def stale_tools(self, tool_names: list[str]) -> list[str]:
        """Return subset of *tool_names* no longer in the schema registry (MCP-only)."""
        available: set[str] = set()
        for schema in self._extra_schemas:
            n = schema.get("function", {}).get("name", "")
            if n:
                available.add(n)
        return [n for n in tool_names if n.startswith(MCP_PREFIX) and n not in available]


    def _mcp_name_available(self, name: str) -> bool:
        """True if *name* matches a schema in `_extra_schemas`."""
        return any(
            s.get("function", {}).get("name", "") == name for s in self._extra_schemas
        )


    def validation_error(
        self,
        call: ToolCall,
        *,
        schemas: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any] | None:
        """Validate a model-generated call before approval/execution.

        Returns a compact error payload for unknown/disabled tools, unknown
        arguments, wrong types, missing required fields, or pathological
        payloads. ``None`` means the call is safe to hand to policy/approval.
        """
        name = str(call.name or "").strip()
        if not name:
            return {
                "error": "tool call has an empty name",
                "code": "unknown_tool",
                "hint": "只重试一次，输出一个已提供的工具名。",
            }
        if name in self.disabled_tools:
            return {
                "error": f"tool disabled for this turn: {name}",
                "code": "tool_disabled",
                "hint": "该工具在本轮被用户关闭（例如联网搜索开关），不要重试",
            }
        if self.tool_allowlist is not None and name not in self.tool_allowlist:
            return {
                "error": f"tool not allowed for this agent: {name}",
                "code": "tool_not_allowed",
                "hint": "只使用已提供的工具；不要猜测或调用被裁剪的工具。",
            }
        entries = schemas if schemas is not None else self.schemas()
        entry = next(
            (
                item
                for item in entries
                if isinstance(item, dict)
                and str((item.get("function") or {}).get("name") or "") == name
            ),
            None,
        )
        if entry is None:
            return {
                "error": f"Unknown tool: {name}",
                "code": "unknown_tool",
                "hint": "只使用已提供的工具；不要执行这个调用。",
            }
        fn = entry.get("function") if isinstance(entry, dict) else None
        parameters = fn.get("parameters") if isinstance(fn, dict) else None
        if not isinstance(parameters, dict):
            return None
        if not isinstance(call.arguments, dict):
            return {
                "error": f"Invalid arguments for {name}: arguments must be a JSON object",
                "code": "invalid_tool_arguments",
                "hint": "只修正参数后重试一次；本次未执行。",
            }
        size_error = argument_size_error(call.arguments)
        if size_error is not None:
            return {
                "error": f"Invalid arguments for {name}: {size_error}",
                "code": "tool_arguments_too_large",
                "hint": "只修正参数后重试一次；本次未执行。",
            }
        error = validate_arguments(call.arguments, parameters)
        if error is not None:
            return {
                "error": f"Invalid arguments for {name}: {error}",
                "code": "invalid_tool_arguments",
                "hint": "只修正参数后重试一次；本次未执行。",
            }
        return None

