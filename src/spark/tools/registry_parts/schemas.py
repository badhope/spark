"""ToolRegistry schema methods."""

from __future__ import annotations

from typing import Any

from spark.edit.tool import apply_edit_diff
from spark.lsp import tools as lsp_tools
from spark.models import ToolCall, ToolResult
from spark.tools import fs
from spark.tools.registry_base import (
    POST_WRITE_TOOLS,
)
from spark.tools.registry_schemas.browser_tool_schemas import browser_tool_schemas
from spark.tools.registry_schemas.core_tool_schemas import core_tool_schemas
from spark.tools.registry_schemas.git_tool_schemas import git_tool_schemas
from spark.tools.registry_schemas.runtime_tool_schemas import runtime_tool_schemas
from spark.tools.registry_schemas.search_tool_schemas import search_tool_schemas


class SchemaMixin:
    """Schema assembly and approval helpers."""

    def schemas(self) -> list[dict[str, Any]]:
        cache_key = (
            self._schema_revision,
            len(self._extra_schemas),
            len(self._plugin_schemas),
            # Distinguish "no allowlist" (None) from "empty allowlist" (set()):
            # both used to collapse to frozenset() and could return a stale full
            # schema list after a chat-only surface was applied.
            None if self.tool_allowlist is None else frozenset(self.tool_allowlist),
            frozenset(self._disabled_tools),
        )
        if self._schema_cache_key == cache_key and self._schema_cache is not None:
            return self._schema_cache
        builtin = [
            *core_tool_schemas(),
            *search_tool_schemas(),
            *browser_tool_schemas(),
            *runtime_tool_schemas(),
            *git_tool_schemas(),
        ]
        schemas = builtin + self._extra_schemas + self._plugin_schemas
        if self.tool_allowlist is not None:
            schemas = [
                s
                for s in schemas
                if s.get("function", {}).get("name", "") in self.tool_allowlist
            ]
        if self.disabled_tools:
            schemas = [
                s
                for s in schemas
                if s.get("function", {}).get("name", "") not in self.disabled_tools
            ]
        self._schema_cache_key = cache_key
        self._schema_cache = schemas
        return schemas


    def add_mcp_schema(self, schema: dict[str, Any]) -> None:
        self._extra_schemas.append(schema)
        self._schema_revision += 1


    def _with_diagnostics(
        self, name: str, arguments: dict[str, Any], result: ToolResult
    ) -> ToolResult:
        """Attach diagnostics after a successful edit, only for a live LSP client.

        Starting a language server is an execute/approval action. A write must
        never trigger that implicitly, so this is a no-op unless the same
        registry already has a running client (e.g. the agent called
        lsp_definition earlier in the turn).
        """
        if name not in POST_WRITE_TOOLS or not result.ok:
            return result
        raw_path = str(result.payload.get("path") or arguments.get("path") or "")
        if not raw_path:
            return result
        try:
            path = self.ctx.sandbox.resolve(raw_path)
        except Exception:
            return result
        if self.lsp_manager.running_client(path) is None:
            return result
        try:
            diagnostic_result = lsp_tools.lsp_diagnostics(
                self.ctx,
                self.lsp_manager,
                lsp_tools.LSPDiagnosticsArgs(path=str(path)),
            )
        except Exception as exc:  # pragma: no cover - diagnostics must not break a write
            result.payload["diagnostics_error"] = str(exc)
            return result
        if not diagnostic_result.ok:
            result.payload["diagnostics_error"] = diagnostic_result.payload.get("error", "")
            return result
        items = diagnostic_result.payload.get("diagnostics") or []
        result.payload["diagnostics"] = items
        result.payload["diagnostics_count"] = len(items)
        result.payload["diagnostics_source"] = diagnostic_result.payload.get("source", "lsp")
        if not items:
            result.payload["diagnostics_clean"] = True
        return result


    def close(self) -> None:
        """Close lazily-started language servers owned by this registry."""
        self.lsp_manager.close()


    def approval_summary(self, call: ToolCall) -> tuple[str, str | None]:
        if call.name == "write_file":
            path = str(call.arguments.get("path", ""))
            content = str(call.arguments.get("content", ""))
            return fs.write_summary(path, content), fs.diff_for_write(
                self.ctx.sandbox, path, content
            )
        if call.name == "apply_patch":
            diff = fs.patch_diff(
                self.ctx.sandbox,
                str(call.arguments.get("path", "")),
                str(call.arguments.get("old_text", "")),
                str(call.arguments.get("new_text", "")),
            )
            return diff, diff
        if call.name == "apply_edit":
            diff = apply_edit_diff(
                self.ctx.sandbox,
                str(call.arguments.get("path", "")),
                str(call.arguments.get("content", "")),
            )
            return diff, diff
        if call.name == "run_shell":
            cmd = str(call.arguments.get("command", ""))[:200]
            cwd = str(call.arguments.get("cwd") or ".")
            text = f"run_shell cwd={cwd}\n{cmd}"
            return text, None
        if call.name in {"lsp_rename", "rename_symbol"}:
            path = str(call.arguments.get("path", ""))
            new_name = str(call.arguments.get("new_name", ""))
            dry = bool(call.arguments.get("dry_run", True))
            return (
                f"{call.name} path={path} new_name={new_name} dry_run={dry}",
                None,
            )
        if call.name == "bg_start":
            cmd = str(call.arguments.get("command", ""))[:200]
            cwd = str(call.arguments.get("cwd") or ".")
            text = f"bg_start cwd={cwd}\n{cmd}"
            return text, None
        return f"{call.name} {call.arguments}", None

