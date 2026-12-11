from __future__ import annotations

import asyncio

from spark.config import McpServerConfig
from spark.models import ToolResult
from spark.tools.mcp_bridge import McpBridge


class _FakeServer:
    def __init__(self, cfg: McpServerConfig, results: list[ToolResult]) -> None:
        self.cfg = cfg
        self.results = list(results)
        self.calls = 0

    async def call(self, name: str, arguments: dict) -> ToolResult:
        self.calls += 1
        return self.results.pop(0)


def _bridge_with(server: _FakeServer) -> McpBridge:
    bridge = McpBridge()
    bridge.servers[server.cfg.name] = server  # type: ignore[assignment]
    bridge._ensure_runtime(server.cfg.name, server.cfg)
    return bridge


def test_mcp_minute_quota_denies_third_call() -> None:
    cfg = McpServerConfig(
        name="quota", command="true", max_calls_per_minute=2,
        failure_threshold=5, cooldown_sec=30,
    )
    server = _FakeServer(cfg, [ToolResult(ok=True, payload={"text": "a"}) for _ in range(3)])
    bridge = _bridge_with(server)

    async def run():
        first = await bridge._call_on_owner("mcp__quota__echo", {})
        second = await bridge._call_on_owner("mcp__quota__echo", {})
        third = await bridge._call_on_owner("mcp__quota__echo", {})
        await bridge.close()
        return first, second, third

    first, second, third = asyncio.run(run())
    assert first.ok and second.ok
    assert third.ok is False
    assert third.payload["code"] == "mcp_rate_limited"
    assert server.calls == 2


def test_mcp_consecutive_failures_open_circuit() -> None:
    cfg = McpServerConfig(
        name="circuit", command="true", max_calls_per_minute=0,
        failure_threshold=2, cooldown_sec=60,
    )
    server = _FakeServer(
        cfg,
        [ToolResult(ok=False, payload={"error": "boom"}) for _ in range(3)],
    )
    bridge = _bridge_with(server)

    async def run():
        first = await bridge._call_on_owner("mcp__circuit__echo", {})
        second = await bridge._call_on_owner("mcp__circuit__echo", {})
        third = await bridge._call_on_owner("mcp__circuit__echo", {})
        snapshot = bridge.runtime_snapshot()["circuit"]
        await bridge.close()
        return first, second, third, snapshot

    first, second, third, snapshot = asyncio.run(run())
    assert first.ok is False and second.ok is False
    assert third.ok is False
    assert third.payload["code"] == "mcp_circuit_open"
    assert server.calls == 2
    assert snapshot["circuit_open"] is True
    assert snapshot["failures"] == 2


def test_mcp_success_resets_consecutive_failures() -> None:
    cfg = McpServerConfig(
        name="reset", command="true", max_calls_per_minute=0,
        failure_threshold=3, cooldown_sec=60,
    )
    server = _FakeServer(
        cfg,
        [
            ToolResult(ok=False, payload={"error": "once"}),
            ToolResult(ok=True, payload={"text": "ok"}),
            ToolResult(ok=False, payload={"error": "again"}),
        ],
    )
    bridge = _bridge_with(server)

    async def run():
        for _ in range(3):
            await bridge._call_on_owner("mcp__reset__echo", {})
        snapshot = bridge.runtime_snapshot()["reset"]
        await bridge.close()
        return snapshot

    snapshot = asyncio.run(run())
    assert snapshot["circuit_open"] is False
    assert snapshot["consecutive_failures"] == 1
    assert snapshot["calls"] == 3
