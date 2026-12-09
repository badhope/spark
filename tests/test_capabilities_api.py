"""Read-only capability registry: tools + skills + MCP in one auditable view."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

from spark.config import SparkConfig
from spark.platform.config.models import McpServerConfig
from spark.web._handlers_capabilities import handle_capabilities


class FakeHandler:
    def __init__(self, state: Any) -> None:
        self.server = SimpleNamespace(state=state)
        self.code: int | None = None
        self.body: Any = None

    def _json(self, code: int, body: Any) -> None:
        self.code = code
        self.body = body


class FakeRegistry:
    def schemas(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "read_file",
                    "description": "Read a workspace file.",
                    "parameters": {
                        "type": "object",
                        "properties": {"path": {"type": "string"}},
                    },
                },
            },
            {
                "type": "function",
                "function": {
                    "name": "mcp__github__issue",
                    "description": "Create an issue.",
                    "parameters": {"type": "object", "properties": {}},
                },
            },
        ]


def _state(tmp_path: Path) -> SimpleNamespace:
    skill = tmp_path / ".spark" / "skills" / "debug.md"
    skill.parent.mkdir(parents=True)
    skill.write_text(
        "---\nname: debug\ndescription: Reproduce and isolate failures.\n---\n\nbody",
        encoding="utf-8",
    )
    cfg = SparkConfig()
    cfg.mcp_servers = [
        McpServerConfig(
            name="github",
            transport="streamable_http",
            env={"GITHUB_TOKEN": "super-secret"},
            readonly_tools=["issue.list"],
        ),
        McpServerConfig(name="broken", command="missing-binary"),
    ]
    return SimpleNamespace(
        workdir=tmp_path,
        cfg=cfg,
        loop=SimpleNamespace(registry=FakeRegistry()),
        mcp_bridge=SimpleNamespace(servers={"github": object()}, errors=["MCP broken failed"]),
    )


def test_capability_registry_aggregates_sources_without_leaking_secrets(tmp_path: Path) -> None:
    handler = FakeHandler(_state(tmp_path))
    handle_capabilities(handler)

    assert handler.code == 200
    assert handler.body["version"] == 1
    assert handler.body["counts"] == {"tool": 1, "skill": 1, "mcp": 2}
    ids = {item["id"] for item in handler.body["items"]}
    assert ids == {"tool:read_file", "skill:debug", "mcp:github", "mcp:broken"}
    tool = next(item for item in handler.body["items"] if item["id"] == "tool:read_file")
    assert tool["scope"] == "session" and tool["source"] == "registry"
    skill = next(item for item in handler.body["items"] if item["id"] == "skill:debug")
    assert skill["scope"] == "workspace" and skill["source"] == "project"
    github = next(item for item in handler.body["items"] if item["id"] == "mcp:github")
    assert github["scope"] == "global" and github["source"] == "config"
    assert github["status"] == "ready"
    assert github["config"]["tool_count"] == 1
    broken = next(item for item in handler.body["items"] if item["id"] == "mcp:broken")
    assert broken["status"] == "error"
    assert broken["error"]["code"] == "mcp_start"

    payload = json.dumps(handler.body, ensure_ascii=False)
    assert "super-secret" not in payload
    assert "GITHUB_TOKEN" not in payload
    assert str(tmp_path) not in payload
