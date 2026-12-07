"""Built-in tool schema registry and dispatcher."""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from pydantic import BaseModel

from spark.config import SparkConfig
from spark.models import ToolResult
from spark.ports.exec import ExecSandbox
from spark.ports.mcp import McpGateway

if TYPE_CHECKING:
    from spark.ports.patch import PatchApplier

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

# The smallest useful coding surface when the window cannot carry all 79
# built-in schemas. Ordered by utility, not by registry order: a 4k window
# must still be able to read, write, search, execute and verify.
MINIMAL_TOOL_NAMES = (
    "read_file",
    "write_file",
    "apply_patch",
    "list_dir",
    "grep",
    "run_shell",
    "run_tests",
    "update_plan",
    "ask_user",
    "task",
    "glob",
    "apply_edit",
)

@dataclass
class ToolContext:
    sandbox: ExecSandbox
    config: SparkConfig
    mcp_call: Callable[[str, dict[str, Any]], Awaitable[ToolResult]] | None = None
    # P2：MCP 全能力——bridge 引用（resources/prompts 聚合）
    mcp_bridge: McpGateway | None = None
    patch_applier: "PatchApplier | None" = None
    task_runner: Any = None
    task_runner_parallel: Any = None
    #: Awaitable(question, options) -> answer. None when the surface cannot ask
    #: (CLI exec / ACP), in which case the tool reports that instead of hanging.
    question_asker: Any = None

    def __post_init__(self) -> None:
        if self.patch_applier is None:
            from spark.edit.tool import LocalPatchApplier

            self.patch_applier = LocalPatchApplier()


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
