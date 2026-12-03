from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

from spark.config import McpServerConfig, SparkConfig
from spark.sandbox import WorkdirSandbox
from spark.tools.mcp_bridge import McpBridge
from spark.tools.registry import ToolContext, ToolRegistry

ROOT = Path(__file__).resolve().parents[1]
ECHO = ROOT / "examples" / "mcp" / "echo_server.py"


def _read_audit(path: Path) -> list[dict]:
    assert path.exists(), "audit log was not created"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line]


@pytest.mark.asyncio
async def test_mcp_start_and_call_are_audited(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    audit = tmp_path / "audit.jsonl"
    monkeypatch.setenv("SPARK_AUDIT_LOG", str(audit))
    cfg = SparkConfig()
    cfg.provider.name = "mock"
    cfg.agent.approval = "full-auto"
    registry = ToolRegistry(ToolContext(sandbox=WorkdirSandbox(tmp_path), config=cfg))
    bridge = McpBridge()
    try:
        await bridge.start(
            [McpServerConfig(name="demo", command=sys.executable, args=["-u", str(ECHO)])],
            registry,
        )
        assert "demo" in bridge.servers
        result = await bridge.call("mcp__demo__echo", {"text": "audit-me"})
        assert result.ok
    finally:
        await bridge.close()

    entries = _read_audit(audit)
    kinds = [entry["kind"] for entry in entries]
    assert "mcp_server_started" in kinds
    assert "mcp_tool_called" in kinds
    started = next(e for e in entries if e["kind"] == "mcp_server_started")
    assert started["server"] == "demo"
    assert started["tools"] >= 1
    called = next(e for e in entries if e["kind"] == "mcp_tool_called")
    assert called["server"] == "demo"
    assert called["tool"] == "echo"
    assert called["ok"] is True


@pytest.mark.asyncio
async def test_mcp_failed_start_is_audited(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    audit = tmp_path / "audit.jsonl"
    monkeypatch.setenv("SPARK_AUDIT_LOG", str(audit))
    cfg = SparkConfig()
    cfg.provider.name = "mock"
    registry = ToolRegistry(ToolContext(sandbox=WorkdirSandbox(tmp_path), config=cfg))
    bridge = McpBridge()
    try:
        await bridge.start(
            [McpServerConfig(name="dead", command=sys.executable, args=["-c", "raise SystemExit(3)"])],
            registry,
        )
    finally:
        await bridge.close()

    entries = _read_audit(audit)
    failed = [e for e in entries if e["kind"] == "mcp_server_failed"]
    assert failed
    assert failed[0]["server"] == "dead"


def test_mcp_settings_change_is_audited(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from types import SimpleNamespace

    from spark.config import SparkConfig
    from spark.web._handlers_settings import _apply_mcp_servers

    audit = tmp_path / "settings-audit.jsonl"
    monkeypatch.setenv("SPARK_AUDIT_LOG", str(audit))
    cfg = SparkConfig()
    cfg.mcp_servers = [McpServerConfig(name="old", command="npx", args=["old-server"])]
    state = SimpleNamespace(cfg=cfg, boot_mcp=lambda: [])

    _apply_mcp_servers(
        state,
        [
            {"name": "old", "command": "npx", "args": ["old-server"]},
            {"name": "new", "command": "uvx", "args": ["new-server"]},
        ],
    )
    entries = _read_audit(audit)
    changed = next(e for e in entries if e["kind"] == "mcp_settings_changed")
    assert changed["servers"] == ["old", "new"]
    assert changed["added"] == ["new"]
    assert changed["removed"] == []
