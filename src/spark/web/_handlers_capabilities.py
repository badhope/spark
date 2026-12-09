"""Read-only capability registry: tools, skills and MCP servers in one view.

This endpoint answers "what can Spark use right now?" without inventing a new
execution layer. Every item is derived from the same registries the agent
already consumes:

* tools: the live ``ToolRegistry`` schemas (built-ins, plugins, MCP namespaces)
* skills: ``spark.skills.discover_skills``
* MCP servers: configured ``cfg.mcp_servers`` plus the bridge's connection state

安全边界：只给名称、用途、状态和参数名；不返回 MCP env/header、API key、
技能正文、文件绝对路径或工具实现细节。
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from spark.web._httpbase import HandlerBase
from spark.web._routing import _route_state

_MAX_SUMMARY = 180
_KIND_ORDER = {"tool": 0, "skill": 1, "mcp": 2}


def _summary(value: Any, fallback: str) -> str:
    text = " ".join(str(value or "").split())
    if not text:
        text = fallback
    return text[:_MAX_SUMMARY]


def _schema_name(schema: dict[str, Any]) -> str:
    fn = schema.get("function") if isinstance(schema, dict) else None
    if not isinstance(fn, dict):
        return ""
    return str(fn.get("name") or "").strip()


def _skill_origin(path: Path, workdir: Path) -> tuple[str, str]:
    """Return (scope, source) from the path that discovery actually read."""
    resolved = path.resolve()
    try:
        resolved.relative_to(workdir.resolve())
        return "workspace", "project"
    except ValueError:
        pass
    try:
        resolved.relative_to((Path.home() / ".claude" / "skills").resolve())
        return "user", "claude"
    except ValueError:
        return "global", "local"


def _tool_items(schemas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for schema in schemas:
        fn = schema.get("function") if isinstance(schema, dict) else None
        if not isinstance(fn, dict):
            continue
        name = _schema_name(schema)
        if not name or name.startswith("mcp__"):
            # Individual MCP tools belong to their server capability; listing
            # both levels would duplicate the same surface in the UI.
            continue
        params_raw = fn.get("parameters")
        params: dict[str, Any] = params_raw if isinstance(params_raw, dict) else {}
        properties_raw = params.get("properties")
        properties: dict[str, Any] = properties_raw if isinstance(properties_raw, dict) else {}
        items.append(
            {
                "id": f"tool:{name}",
                "kind": "tool",
                "name": name,
                "summary": _summary(fn.get("description"), name),
                "enabled": True,
                "scope": "session",
                "source": "registry",
                "status": "ready",
                "config": {
                    "parameters": sorted(str(key) for key in properties),
                    "parameter_count": len(properties),
                },
                "triggers": [name],
            }
        )
    return items


def _skill_items(workdir: Path) -> list[dict[str, Any]]:
    try:
        from spark.skills import discover_skills

        skills = discover_skills(workdir)
    except Exception:
        return []
    items: list[dict[str, Any]] = []
    for skill in skills:
        scope, source = _skill_origin(skill.path, workdir)
        items.append(
            {
                "id": f"skill:{skill.name}",
                "kind": "skill",
                "name": skill.name,
                "summary": _summary(skill.description or skill.when_to_use, skill.name),
                "enabled": True,
                "scope": scope,
                "source": source,
                "status": "ready",
                "config": {},
                "triggers": [skill.name],
            }
        )
    return items


def _mcp_items(state: Any, schemas: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cfg = getattr(state, "cfg", None)
    servers = getattr(cfg, "mcp_servers", None) or []
    bridge = getattr(state, "mcp_bridge", None)
    connected = set(getattr(bridge, "servers", {}) or {}) if bridge is not None else set()
    errors = list(getattr(bridge, "errors", []) or []) if bridge is not None else []

    items: list[dict[str, Any]] = []
    for server in servers:
        name = str(getattr(server, "name", "") or "").strip()
        if not name:
            continue
        if bridge is None:
            status = "disabled"
        elif name in connected:
            status = "ready"
        elif any(str(error).startswith(f"MCP {name} failed") for error in errors):
            status = "error"
        else:
            status = "connecting"
        tool_count = sum(
            1
            for schema in schemas
            if _schema_name(schema).startswith(f"mcp__{name}__")
        )
        items.append(
            {
                "id": f"mcp:{name}",
                "kind": "mcp",
                "name": name,
                "summary": f"{getattr(server, 'transport', 'stdio') or 'stdio'} MCP server",
                "enabled": True,
                "scope": "global",
                "source": "config",
                "status": status,
                "config": {
                    "transport": str(getattr(server, "transport", "stdio") or "stdio"),
                    "tool_count": tool_count,
                    "readonly_tools": len(getattr(server, "readonly_tools", []) or []),
                    "allowed_tools": len(getattr(server, "allowed_tools", []) or []),
                },
                "triggers": [name],
                **(
                    {"error": {"code": "mcp_start", "message": "server failed to start"}}
                    if status == "error"
                    else {}
                ),
            }
        )
    return items


def _live_schemas(state: Any) -> list[dict[str, Any]]:
    # The live loop owns plugins, MCP registrations and the session tool preset.
    # A freshly built registry would look similar but report a different surface;
    # returning an empty list is truthful until the runtime exists.
    loop = getattr(state, "loop", None)
    registry = getattr(loop, "registry", None)
    if registry is None:
        return []
    try:
        return list(registry.schemas())
    except Exception:
        return []


def handle_capabilities(handler: HandlerBase) -> None:
    state = _route_state(handler)
    schemas = _live_schemas(state)
    workdir_raw = getattr(state, "workdir", ".")
    workdir = Path(workdir_raw) if isinstance(workdir_raw, (str, Path)) else Path(".")
    items = [
        *_tool_items(schemas),
        *_skill_items(workdir),
        *_mcp_items(state, schemas),
    ]
    items.sort(key=lambda item: (_KIND_ORDER.get(str(item["kind"]), 9), str(item["name"])))
    handler._json(
        200,
        {
            "version": 1,
            "generated_at": datetime.now(UTC).isoformat(),
            "counts": {
                kind: sum(1 for item in items if item["kind"] == kind)
                for kind in ("tool", "skill", "mcp")
            },
            "items": items,
        },
    )
