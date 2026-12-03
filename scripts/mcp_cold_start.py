"""MCP 冷启动采样（CP-02）。

每次采样都起一个全新的 Python 子进程、导入 Spark、启动一个真实 stdio MCP
server，避免把进程内重启耗时冒充冷启动。默认用仓库内的最小 FastMCP echo
server，不依赖外网。

用法：

    uv run python scripts/mcp_cold_start.py --runs 7

输出 wall（含解释器启动）与 bridge（只含 McpBridge.start）两组 p50/p95。
"""

from __future__ import annotations

import argparse
import json
import math
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SERVER = ROOT / "examples" / "mcp" / "echo_server.py"


def _nearest_rank(values: list[float], percent: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return 0.0
    index = max(0, min(len(ordered) - 1, math.ceil(percent / 100.0 * len(ordered)) - 1))
    return round(ordered[index], 1)


def _run_child(server: Path) -> int:
    from spark.asyncutil import run_coroutine_sync
    from spark.config import McpServerConfig, SparkConfig
    from spark.sandbox import WorkdirSandbox
    from spark.tools.mcp_bridge import McpBridge
    from spark.tools.registry import ToolContext, ToolRegistry

    cfg = SparkConfig()
    cfg.provider.name = "mock"
    cfg.agent.approval = "full-auto"
    registry = ToolRegistry(ToolContext(sandbox=WorkdirSandbox(ROOT), config=cfg))
    bridge = McpBridge()
    started = time.perf_counter()
    try:
        run_coroutine_sync(
            bridge.start(
                [McpServerConfig(name="cold", command=sys.executable, args=["-u", str(server)])],
                registry,
            )
        )
        elapsed = (time.perf_counter() - started) * 1000.0
        print(
            json.dumps(
                {
                    "bridge_ms": round(elapsed, 1),
                    "servers": len(bridge.servers),
                    "tools": sum(len(conn.tools) for conn in bridge.servers.values()),
                    "errors": list(bridge.errors),
                },
                ensure_ascii=False,
            )
        )
    finally:
        try:
            run_coroutine_sync(bridge.close())
        except Exception:  # noqa: BLE001 - 采样脚本的清理失败不改变测量结果
            pass
    return 0


def _sample_once(server: Path, timeout: float) -> dict:
    started = time.perf_counter()
    proc = subprocess.run(
        [sys.executable, str(Path(__file__).resolve()), "--child", "--server", str(server)],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    wall_ms = round((time.perf_counter() - started) * 1000.0, 1)
    if proc.returncode != 0:
        raise RuntimeError(f"child failed ({proc.returncode}): {proc.stderr[-500:]}")
    payload = None
    for line in reversed(proc.stdout.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                payload = json.loads(line)
                break
            except ValueError:
                continue
    if payload is None:
        raise RuntimeError(f"child produced no JSON: {proc.stdout[-500:]}")
    payload["wall_ms"] = wall_ms
    payload["errors"] = payload.get("errors") or [
        line for line in proc.stderr.splitlines() if "ERROR" in line][:2]
    return payload


def main() -> int:
    parser = argparse.ArgumentParser(description="Measure MCP cold-start latency")
    parser.add_argument("--runs", type=int, default=7, help="number of fresh processes")
    parser.add_argument("--server", type=Path, default=DEFAULT_SERVER)
    parser.add_argument("--timeout", type=float, default=45.0, help="per-run timeout (seconds)")
    parser.add_argument("--json", action="store_true", help="print machine-readable JSON")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()

    server = args.server.resolve()
    if args.child:
        return _run_child(server)

    if not server.exists():
        print(f"MCP server not found: {server}", file=sys.stderr)
        return 2

    samples: list[dict] = []
    for index in range(max(1, args.runs)):
        sample = _sample_once(server, args.timeout)
        samples.append(sample)
        print(
            f"run {index + 1}/{args.runs}: wall={sample['wall_ms']}ms "
            f"bridge={sample['bridge_ms']}ms tools={sample['tools']} "
            f"errors={len(sample['errors'])}",
            file=sys.stderr,
        )

    wall = [float(s["wall_ms"]) for s in samples]
    bridge = [float(s["bridge_ms"]) for s in samples]
    summary = {
        "runs": len(samples),
        "server": str(server),
        "wall_ms": {
            "p50": _nearest_rank(wall, 50),
            "p95": _nearest_rank(wall, 95),
            "min": round(min(wall), 1),
            "max": round(max(wall), 1),
        },
        "bridge_ms": {
            "p50": _nearest_rank(bridge, 50),
            "p95": _nearest_rank(bridge, 95),
            "min": round(min(bridge), 1),
            "max": round(max(bridge), 1),
        },
        "tools": samples[0]["tools"],
        "errors": samples[0]["errors"],
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print("\nMCP cold start")
        print(f"  runs: {summary['runs']}  server: {Path(summary['server']).name}")
        print(
            "  wall  p50/p95: "
            f"{summary['wall_ms']['p50']} / {summary['wall_ms']['p95']} ms "
            f"(min {summary['wall_ms']['min']}, max {summary['wall_ms']['max']})"
        )
        print(
            "  bridge p50/p95: "
            f"{summary['bridge_ms']['p50']} / {summary['bridge_ms']['p95']} ms "
            f"(min {summary['bridge_ms']['min']}, max {summary['bridge_ms']['max']})"
        )
        print(f"  tools: {summary['tools']}  errors: {summary['errors'] or 'none'}")
    return 0 if all(not s["errors"] for s in samples) else 1


if __name__ == "__main__":
    raise SystemExit(main())
