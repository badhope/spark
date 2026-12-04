"""W3: plugin SDK is importable without Spark internals."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from spark.plugin_api import (
    PLUGIN_API_VERSION,
    PluginRequest,
    ToolResult,
    read_request,
    write_result,
)


def test_request_and_result_roundtrip(monkeypatch, capsys) -> None:
    import io

    monkeypatch.setattr(sys, "stdin", io.StringIO('{"tool":"greet","arguments":{"name":"Spark"}}'))
    request = read_request()
    assert request == PluginRequest(tool="greet", arguments={"name": "Spark"})
    write_result(ToolResult(call_id=request.tool, ok=True, content="Hello"))
    body = json.loads(capsys.readouterr().out)
    assert body == {"ok": True, "payload": {"output": "Hello"}}
    assert PLUGIN_API_VERSION == "1"


def test_example_uses_only_plugin_api() -> None:
    root = Path(__file__).resolve().parents[1]
    code = (root / "examples" / "plugin-hello" / "main.py").read_text()
    assert "from spark.plugin_api import" in code
    assert "spark." not in code.replace("spark.plugin_api", "")


def test_example_runs() -> None:
    root = Path(__file__).resolve().parents[1]
    run = subprocess.run(
        [sys.executable, str(root / "examples" / "plugin-hello" / "main.py")],
        input='{"tool":"greet","arguments":{"name":"Spark"}}',
        text=True,
        capture_output=True,
        env={"PYTHONPATH": str(root / "src")},
    )
    assert run.returncode == 0, run.stderr
    assert json.loads(run.stdout)["payload"]["output"] == "Hello, Spark!"
