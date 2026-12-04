"""Built-in tool schema registry and dispatcher."""
from __future__ import annotations

import json
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

from pydantic import BaseModel

from spark import git_memory
from spark.config import SparkConfig
from spark.edit.tool import ApplyEditArgs, apply_edit
from spark.lsp import tools as lsp_tools
from spark.models import ToolCall, ToolResult
from spark.sandbox import WorkdirSandbox
from spark.tools import (
    astgrep,
    bg,
    browser,
    diagnostics,
    fs,
    gitops,
    goal,
    notebook,
    pr_tools,
    repo_context,
    search,
    semantic,
    shell,
    web,
)

MCP_PREFIX = "mcp__"
POST_WRITE_TOOLS = {"write_file", "apply_patch", "apply_edit"}

# Coding 工作台的最小工具面：覆盖读、写、检索、执行、测试、git 与交互。
# 浏览器 / LSP / PR / 工作流 / 后台任务等大块 schema 不进入每轮上下文。
CODING_TOOL_ALLOWLIST = frozenset({
    "read_file", "list_dir", "write_file", "apply_patch", "apply_edit",
    "run_shell", "semantic_search", "grep", "glob", "ast_grep", "diagnostics",
    "find_symbol", "repo_context", "run_tests", "task", "ask_user",
    "update_plan", "git_status", "git_diff", "git_add", "git_commit",
    "load_skill",
})


@dataclass
class ToolContext:
    sandbox: WorkdirSandbox
    config: SparkConfig
    mcp_call: Callable[[str, dict[str, Any]], Awaitable[ToolResult]] | None = None
    # P2：MCP 全能力——bridge 引用（resources/prompts 聚合）
    mcp_bridge: Any = None
    task_runner: Any = None
    task_runner_parallel: Any = None
    #: Awaitable(question, options) -> answer. None when the surface cannot ask
    #: (CLI exec / ACP), in which case the tool reports that instead of hanging.
    question_asker: Any = None


ToolHandler = Callable[[ToolContext, dict[str, Any]], ToolResult]


def _schema(
    name: str, description: str, properties: dict[str, Any], required: list[str]
) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": name,
            "description": description,
            "parameters": {
                "type": "object",
                "properties": properties,
                "required": required,
                # Tool schemas are contracts, not suggestions: reject typos
                # such as ``run_tests.command`` before approval/execution.
                "additionalProperties": False,
            },
        },
    }


def _flatten_optional(spec: dict[str, Any]) -> dict[str, Any]:
    """Turn Pydantic's ``anyOf: [{type: string}, {type: null}]`` into ``string``.

    OpenAI-compatible providers vary in how much JSON Schema they accept; the
    original hand-written schemas used a single type for optional fields, and
    some gateways reject ``anyOf``. Keep only the non-null branch when it is
    unambiguous (``str | None``, ``int | None``, ...).
    """
    branches = spec.get("anyOf")
    if isinstance(branches, list):
        non_null = [b for b in branches if isinstance(b, dict) and b.get("type") != "null"]
        if len(non_null) == 1:
            merged = dict(non_null[0])
            for key, value in spec.items():
                if key != "anyOf" and key not in merged:
                    merged[key] = value
            return merged
    return spec


def _schema_from_model(
    name: str,
    description: str,
    model: type[BaseModel],
    *,
    descriptions: dict[str, str] | None = None,
    exclude: set[str] | None = None,
) -> dict[str, Any]:
    """Build a tool schema from the same Pydantic model the tool validates with.

    The hand-written schema and the runtime ``model_validate`` used to live in
    two places; a field could be required in one and optional in the other.
    Deriving the JSON Schema from the model removes that drift. Property
    descriptions stay overridable until the models carry their own
    ``Field(description=...)``.
    """
    raw = model.model_json_schema()
    properties: dict[str, Any] = {}
    for key, value in (raw.get("properties") or {}).items():
        if not isinstance(value, dict):
            continue
        if exclude and key in exclude:
            continue
        cleaned = _flatten_optional(dict(value))
        cleaned.pop("title", None)
        if cleaned.get("default", object()) is None:
            # Optional fields in the original schemas had no explicit
            # ``default: null``; some gateways reject null defaults.
            cleaned.pop("default", None)
        if descriptions and key in descriptions:
            cleaned["description"] = descriptions[key]
        elif key == "frame_index":
            cleaned["description"] = (
                "-1 = main page; 0..N = frame index from browser_snapshot frames. "
                "The ref and frame_index must come from the same snapshot."
            )
        properties[key] = cleaned
    return _schema(name, description, properties, list(raw.get("required") or []))
from spark.tools.registry_parts.base import CoreMixin  # noqa: E402
from spark.tools.registry_parts.handlers import HandlersMixin  # noqa: E402
from spark.tools.registry_parts.schemas import SchemaMixin  # noqa: E402


class ToolRegistry(
    CoreMixin,
    SchemaMixin,
    HandlersMixin,
):
    """Built-in tool registry; method groups live in ``registry_parts``."""

    def _build_dispatch_table(self) -> dict[str, Callable]:
        """Return name→handler map.

        Handlers are plain callables: sync functions return ToolResult directly,
        async functions return a coroutine. ``execute`` detects which is which.
        """
        ctx = self.ctx

        out: dict[str, Callable] = {
            # --- fs ---
            "read_file": lambda a: fs.read_file(ctx.sandbox, fs.ReadFileArgs.model_validate(a)),
            "list_dir": lambda a: fs.list_dir(ctx.sandbox, fs.ListDirArgs.model_validate(a)),
            "write_file": lambda a: fs.write_file(ctx.sandbox, fs.WriteFileArgs.model_validate(a)),
            "apply_patch": lambda a: fs.apply_patch(ctx.sandbox, fs.ApplyPatchArgs.model_validate(a)),
            "apply_edit": lambda a: apply_edit(ctx.sandbox, ApplyEditArgs.model_validate(a)),
            # --- shell ---
            "run_shell": lambda a: shell.run_shell(
                ctx.sandbox, shell.RunShellArgs.model_validate(a),
                timeout_sec=ctx.config.agent.shell_timeout_sec,
                max_output_chars=ctx.config.agent.max_output_chars,
            ),
            # --- bg ---
            "bg_start": lambda a: bg.bg_start_tool(ctx.sandbox, a),
            "bg_output": lambda a: bg.bg_output_tool(a),
            "bg_kill": lambda a: bg.bg_kill_tool(a),
            "bg_list": lambda a: bg.bg_list_tool(),
            # --- git ---
            "git_status": lambda a: gitops.git_status(ctx.sandbox, gitops.GitStatusArgs.model_validate(a)),
            "git_diff": lambda a: gitops.git_diff(ctx.sandbox, gitops.GitDiffArgs.model_validate(a)),
            "git_log": lambda a: gitops.git_log(ctx.sandbox, gitops.GitLogArgs.model_validate(a)),
            "git_branch": lambda a: gitops.git_branch(ctx.sandbox, gitops.GitBranchArgs.model_validate(a)),
            "git_add": lambda a: gitops.git_add(ctx.sandbox, gitops.GitAddArgs.model_validate(a)),
            "git_commit": lambda a: gitops.git_commit(ctx.sandbox, gitops.GitCommitArgs.model_validate(a)),
            "run_tests": lambda a: gitops.run_tests(ctx.sandbox, gitops.RunTestsArgs.model_validate(a)),
            "worktree_list": lambda a: gitops.worktree_list(ctx.sandbox, gitops.WorktreeListArgs.model_validate(a)),
            "worktree_create": lambda a: gitops.worktree_create(ctx.sandbox, gitops.WorktreeCreateArgs.model_validate(a)),
            "worktree_remove": lambda a: gitops.worktree_remove(ctx.sandbox, gitops.WorktreeRemoveArgs.model_validate(a)),
            "task_begin": lambda a: git_memory.task_begin(ctx.sandbox, git_memory.TaskBeginArgs.model_validate(a)),
            "task_step_commit": lambda a: git_memory.task_step_commit(ctx.sandbox, git_memory.TaskStepCommitArgs.model_validate(a)),
            "task_finish": lambda a: git_memory.task_finish(ctx.sandbox, git_memory.TaskFinishArgs.model_validate(a)),
            # --- search ---
            "grep": lambda a: search.grep_tool(ctx.sandbox, search.GrepArgs.model_validate(a)),
            "ast_grep": lambda a: astgrep.ast_grep_tool(
                ctx.sandbox, astgrep.AstGrepArgs.model_validate(a)
            ),
            "semantic_search": lambda a: semantic.semantic_search(
                ctx, semantic.SemanticSearchArgs.model_validate(a)
            ),
            "diagnostics": lambda a: diagnostics.diagnostics_tool(ctx.sandbox, diagnostics.DiagnosticsArgs.model_validate(a)),
            "find_symbol": lambda a: _find_symbol_tool(ctx, a),
            "lsp_definition": lambda a: lsp_tools.lsp_definition(
                ctx, self.lsp_manager, lsp_tools.LSPPositionArgs.model_validate(a)
            ),
            "lsp_references": lambda a: lsp_tools.lsp_references(
                ctx, self.lsp_manager, lsp_tools.LSPReferencesArgs.model_validate(a)
            ),
            "lsp_hover": lambda a: lsp_tools.lsp_hover(
                ctx, self.lsp_manager, lsp_tools.LSPPositionArgs.model_validate(a)
            ),
            "lsp_symbols": lambda a: lsp_tools.lsp_symbols(
                ctx, self.lsp_manager, lsp_tools.LSPSymbolsArgs.model_validate(a)
            ),
            "lsp_diagnostics": lambda a: lsp_tools.lsp_diagnostics(
                ctx, self.lsp_manager, lsp_tools.LSPDiagnosticsArgs.model_validate(a)
            ),
            "lsp_rename": lambda a: lsp_tools.lsp_rename(
                ctx, self.lsp_manager, lsp_tools.LSPRenameArgs.model_validate(a)
            ),
            "rename_symbol": lambda a: lsp_tools.lsp_rename(
                ctx, self.lsp_manager, lsp_tools.LSPRenameArgs.model_validate(a)
            ),
            "lsp_code_action": lambda a: lsp_tools.lsp_code_action(
                ctx, self.lsp_manager, lsp_tools.LSPCodeActionArgs.model_validate(a)
            ),
            "affected_tests": lambda a: lsp_tools.affected_tests(
                ctx, lsp_tools.AffectedTestsArgs.model_validate(a)
            ),
            "repo_context": lambda a: repo_context.repo_context(
                ctx.sandbox, repo_context.RepoContextArgs.model_validate(a)
            ),
            "mcp_resources": lambda a: _handle_mcp_resources(ctx, a),
            "mcp_prompts": lambda a: _handle_mcp_prompts(ctx, a),
            "glob": lambda a: search.glob_tool(ctx.sandbox, search.GlobArgs.model_validate(a)),
            # --- web ---
            "web_search": lambda a: web.web_search_tool(web.WebSearchArgs.model_validate(a)),
            "web_fetch": lambda a: web.web_fetch_tool(web.WebFetchArgs.model_validate(a)),
            # --- pull requests ---
            "pr_context": lambda a: pr_tools.pr_context(ctx, pr_tools.PrContentViewArgs.model_validate(a)),
            "pr_view": lambda a: pr_tools.pr_view(ctx, pr_tools.PrNumberArgs.model_validate(a)),
            "pr_diff": lambda a: pr_tools.pr_diff(ctx, pr_tools.PrDiffArgs.model_validate(a)),
            "pr_checks": lambda a: pr_tools.pr_checks(ctx, pr_tools.PrChecksArgs.model_validate(a)),
            "pr_review": lambda a: pr_tools.pr_review(ctx, pr_tools.PrReviewArgs.model_validate(a)),
            # --- browser (optional Playwright extra) ---
            "browser_open": lambda a: browser.browser_open(ctx, browser.BrowserArgs.model_validate(a)),
            "browser_search": lambda a: browser.browser_search(ctx, browser.BrowserSearchArgs.model_validate(a)),
            "browser_snapshot": lambda a: browser.browser_snapshot(ctx, browser.BrowserSnapshotArgs.model_validate(a)),
            "browser_click": lambda a: browser.browser_click(ctx, browser.BrowserClickArgs.model_validate(a)),
            "browser_type": lambda a: browser.browser_type(ctx, browser.BrowserTypeArgs.model_validate(a)),
            "browser_press": lambda a: browser.browser_press(ctx, browser.BrowserPressArgs.model_validate(a)),
            "browser_hover": lambda a: browser.browser_hover(ctx, browser.BrowserHoverArgs.model_validate(a)),
            "browser_select": lambda a: browser.browser_select(ctx, browser.BrowserSelectArgs.model_validate(a)),
            "browser_scroll": lambda a: browser.browser_scroll(ctx, browser.BrowserScrollArgs.model_validate(a)),
            "browser_history": lambda a: browser.browser_history(ctx, browser.BrowserHistoryArgs.model_validate(a)),
            "browser_tabs": lambda a: browser.browser_tabs(ctx, browser.BrowserTabsArgs.model_validate(a)),
            "browser_wait": lambda a: browser.browser_wait(ctx, browser.BrowserWaitArgs.model_validate(a)),
            "browser_screenshot": lambda a: browser.browser_screenshot(ctx, browser.BrowserScreenshotArgs.model_validate(a)),
            "browser_viewport": lambda a: browser.browser_viewport(ctx, browser.BrowserViewportArgs.model_validate(a)),
            "browser_eval": lambda a: browser.browser_eval(ctx, browser.BrowserEvalArgs.model_validate(a)),
            "browser_file_upload": lambda a: browser.browser_file_upload(ctx, browser.BrowserFileUploadArgs.model_validate(a)),
            "browser_download": lambda a: browser.browser_download(ctx, browser.BrowserDownloadArgs.model_validate(a)),
            "browser_pdf": lambda a: browser.browser_pdf(ctx, browser.BrowserPDFArgs.model_validate(a)),
            "browser_console": lambda a: browser.browser_console(ctx, browser.BrowserConsoleArgs.model_validate(a)),
            "browser_network": lambda a: browser.browser_network(ctx, browser.BrowserNetworkArgs.model_validate(a)),
            "browser_dialog": lambda a: browser.browser_dialog(ctx, browser.BrowserDialogArgs.model_validate(a)),
            "browser_trace_start": lambda a: browser.browser_trace_start(ctx, browser.BrowserTraceArgs.model_validate(a)),
            "browser_trace_stop": lambda a: browser.browser_trace_stop(ctx, browser.BrowserTraceArgs.model_validate(a)),
            "browser_metrics": lambda a: browser.browser_metrics(ctx, browser.BrowserMetricsArgs.model_validate(a)),
            # --- notebook ---
            "read_notebook": lambda a: notebook.read_notebook(ctx.sandbox, notebook.ReadNotebookArgs.model_validate(a)),
            "notebook_edit": lambda a: notebook.notebook_edit(ctx.sandbox, notebook.NotebookEditArgs.model_validate(a)),
            # --- goal ---
            "goal_update": lambda a: goal.goal_update_tool(goal.GoalUpdateArgs.model_validate(a)),
        }
        return out


    async def execute(self, call: ToolCall) -> ToolResult:
        name = call.name
        try:
            if name in self.disabled_tools:
                return ToolResult(
                    ok=False,
                    payload={
                        "error": f"tool disabled for this turn: {name}",
                        "hint": "该工具在本轮被用户关闭（例如联网搜索开关），不要重试",
                    },
                )
            if name.startswith(MCP_PREFIX) and not self._mcp_name_available(name):
                return ToolResult(
                    ok=False,
                    payload={"error": f"Stale tool call: {name} is no longer available"},
                )

            validation = self.validation_error(call)
            if validation is not None:
                return ToolResult(ok=False, payload=validation)

            if name == "ask_user":
                return await self._handle_ask_user(call.arguments)

            if name == "update_plan":
                return self._handle_update_plan(call.arguments)

            if name == "load_skill":
                return self._handle_load_skill(call.arguments)

            if name == "task":
                return await self._handle_task(call)

            if name.startswith("mcp__") and self.ctx.mcp_call is not None:
                result = await self.ctx.mcp_call(name, call.arguments)
                # 第三方 MCP 输出不可信：包裹 untrusted 围栏（防注入）
                if result.ok and result.payload is not None:
                    from spark.tools.untrusted import payload_text, wrap

                    result.payload = {"content": wrap(payload_text(result.payload))}
                return result

            plugin_handler = self._plugin_handlers.get(name)
            if plugin_handler is not None:
                self.ctx.sandbox.current_tool = name
                try:
                    result = plugin_handler(call.arguments)
                    if hasattr(result, "__await__"):
                        result = await result
                finally:
                    self.ctx.sandbox.current_tool = ""
                return result

            # Built-in tools dispatched via table（缓存：表只含静态内置映射，构建一次）
            if self._dispatch_cache is None:
                self._dispatch_cache = self._build_dispatch_table()
            handler = self._dispatch_cache.get(name)
            if handler is not None:
                # Give the sandbox enough context to attribute a refusal to a
                # tool in the audit trail (it only sees paths otherwise).
                self.ctx.sandbox.current_tool = name
                try:
                    result = handler(call.arguments)
                    if hasattr(result, "__await__"):
                        result = await result
                finally:
                    self.ctx.sandbox.current_tool = ""
                return self._with_diagnostics(name, call.arguments, result)

        except Exception as exc:
            return ToolResult(ok=False, payload={"error": str(exc)})
        return ToolResult(ok=False, payload={"error": f"Unknown tool: {name}"})


def _find_symbol_tool(ctx: ToolContext, arguments: dict[str, Any]) -> Any:
    """find_symbol 的适配层：把沙箱根交给语法索引，并统一成 ToolResult。"""
    from spark.tools.symbols import find_symbol

    symbol = str(arguments.get("symbol") or "").strip()
    mode = str(arguments.get("mode") or "definition").strip()
    if mode not in {"definition", "reference", "both", "callers", "callees", "impact"}:
        return ToolResult(ok=False, payload={"error": "mode must be definition, reference, both, callers, callees or impact"})
    try:
        result = find_symbol(
            ctx.sandbox.root,
            symbol,
            mode=mode,
            depth=int(arguments.get("depth") or 2),
        )
    except Exception as exc:  # aqg: top-level boundary
        return ToolResult(ok=False, payload={"error": f"symbol scan failed: {exc}"})
    if result.get("error"):
        return ToolResult(ok=False, payload=result)
    return ToolResult(ok=True, payload=result)


def _handle_mcp_resources(ctx: ToolContext, arguments: dict[str, Any]) -> Any:
    from spark.tools.untrusted import wrap

    if ctx.mcp_bridge is None:
        return ToolResult(ok=False, payload={"error": "MCP 未启用（未连接任何 server）"})
    action = arguments.get("action", "list")

    async def run() -> ToolResult:
        if action == "read":
            result = await ctx.mcp_bridge.read_resource(
                str(arguments.get("server", "")), str(arguments.get("uri", ""))
            )
            if result.ok and result.payload is not None:
                result.payload = {"contents": wrap(json.dumps(result.payload["contents"], ensure_ascii=False))}
            return result
        return ToolResult(ok=True, payload={"servers": await ctx.mcp_bridge.list_resources()})

    return run()


def _handle_mcp_prompts(ctx: ToolContext, arguments: dict[str, Any]) -> Any:
    if ctx.mcp_bridge is None:
        return ToolResult(ok=False, payload={"error": "MCP 未启用（未连接任何 server）"})
    action = arguments.get("action", "list")

    async def run() -> ToolResult:
        if action == "get":
            return await ctx.mcp_bridge.get_prompt(
                str(arguments.get("server", "")),
                str(arguments.get("name", "")),
                dict(arguments.get("arguments") or {}),
            )
        return ToolResult(ok=True, payload={"servers": await ctx.mcp_bridge.list_prompts()})

    return run()
