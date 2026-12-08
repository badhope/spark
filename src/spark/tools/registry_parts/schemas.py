"""ToolRegistry schema methods."""

from __future__ import annotations

import json
from typing import Any

from spark.core.tokens import estimate_tokens, estimate_tool_overhead
from spark.lsp import tools as lsp_tools
from spark.models import ToolCall, ToolResult
from spark.tools import fs
from spark.tools.registry_base import (
    CODING_TOOL_ALLOWLIST,
    MINIMAL_TOOL_NAMES,
    POST_WRITE_TOOLS,
)
from spark.tools.registry_parts._surface import RegistryMixinSurface
from spark.tools.registry_schemas.browser_tool_schemas import browser_tool_schemas
from spark.tools.registry_schemas.core_tool_schemas import core_tool_schemas
from spark.tools.registry_schemas.git_tool_schemas import git_tool_schemas
from spark.tools.registry_schemas.image_tool_schemas import image_tool_schemas
from spark.tools.registry_schemas.runtime_tool_schemas import runtime_tool_schemas
from spark.tools.registry_schemas.search_tool_schemas import search_tool_schemas


class SchemaMixin(RegistryMixinSurface):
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
            *image_tool_schemas(),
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


    def schemas_for_budget(self, max_tokens: int) -> list[dict[str, Any]]:
        """Return the largest useful tool surface that fits *max_tokens*.

        Large windows keep the full registry unchanged. Small windows get the
        minimal coding surface first, then coding extras, then the remaining
        built-ins and MCP tools. Selection is deterministic and only changes
        which schemas the model sees; handlers and validation stay on the same
        registry. A zero/negative budget returns no tools rather than starving
        the prompt.
        """
        schemas = self.schemas()
        max_tokens = int(max_tokens)
        if not schemas or max_tokens <= 0:
            return []
        cache_key = (self._schema_cache_key, max_tokens)
        if self._budget_schema_cache_key == cache_key and self._budget_schema_cache is not None:
            return self._budget_schema_cache
        costs = {
            str((schema.get("function") or {}).get("name") or ""): estimate_tokens(
                json.dumps(schema, ensure_ascii=False)
            )
            for schema in schemas
        }
        if estimate_tool_overhead(schemas) <= max_tokens:
            self._budget_schema_cache_key = cache_key
            self._budget_schema_cache = schemas
            return schemas

        by_name = {
            str((schema.get("function") or {}).get("name") or ""): schema
            for schema in schemas
        }
        selected: list[str] = []
        used = 0

        def add(name: str) -> None:
            nonlocal used
            schema = by_name.get(name)
            cost = costs.get(name, 0)
            if schema is None or name in selected or used + cost > max_tokens:
                return
            selected.append(name)
            used += cost

        for name in MINIMAL_TOOL_NAMES:
            add(name)
        # Keep the familiar coding surface before optional browser / MCP tools.
        remaining = [name for name in by_name if name not in selected]
        order = {name: index for index, name in enumerate(by_name)}
        priority = {
            name: (
                0
                if name in CODING_TOOL_ALLOWLIST
                else 3
                if name.startswith("mcp__")
                else 1
            )
            for name in remaining
        }
        remaining.sort(key=lambda name: (priority[name], order[name]))
        for name in remaining:
            add(name)
        result = [
            schema
            for schema in schemas
            if str((schema.get("function") or {}).get("name") or "") in selected
        ]
        # Per-schema costs do not include JSON list overhead, so a near-exact
        # budget can still overshoot by a few tokens. Drop the last selected
        # schema until the serialized request actually fits.
        while result and estimate_tool_overhead(result) > max_tokens:
            dropped = str((result[-1].get("function") or {}).get("name") or "")
            selected = [name for name in selected if name != dropped]
            result = [
                schema
                for schema in schemas
                if str((schema.get("function") or {}).get("name") or "") in selected
            ]
        self._budget_schema_cache_key = cache_key
        self._budget_schema_cache = result
        return result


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
            diff = self.ctx.patch_applier.diff(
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

