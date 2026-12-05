"""End-to-end text-only tool protocol over a real loopback HTTP endpoint.

The provider unit tests cover parsing and wire format. This test drives a full
`AgentLoop` turn: the fake OpenAI-compatible server has no native `tools`
field, the model emits a prompt-tool block, Spark executes `read_file`, and the
tool result comes back as a `<tool_response>` on the next HTTP request.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from spark.capabilities import ModelCapabilities
from spark.config import SparkConfig
from spark.core.loop import AgentLoop
from spark.providers.openai_compat import OpenAICompatProvider
from spark.sandbox import WorkdirSandbox
from spark.store import SessionStore
from spark.tools.registry import ToolContext, ToolRegistry


class _PromptToolHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    requests: list[dict] = []

    def do_POST(self) -> None:  # noqa: N802 - http.server contract
        length = int(self.headers.get("content-length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        type(self).requests.append(body)
        contents = [str(m.get("content") or "") for m in body.get("messages", [])]
        if any("<tool_response>" in text for text in contents):
            text = "the note says hello"
        else:
            text = '<tool_call>{"name":"read_file","arguments":{"path":"note.txt"}}</tool_call>'
        frames = [
            {
                "id": "chatcmpl-prompt",
                "object": "chat.completion.chunk",
                "created": 1,
                "model": "text-only",
                "choices": [{"index": 0, "delta": {"role": "assistant", "content": text}, "finish_reason": None}],
            },
            {
                "id": "chatcmpl-prompt",
                "object": "chat.completion.chunk",
                "created": 1,
                "model": "text-only",
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 3, "total_tokens": 13},
            },
        ]
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        for frame in frames:
            self.wfile.write(b"data: " + json.dumps(frame).encode() + b"\n\n")
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()

    def log_message(self, *args: object) -> None:
        pass


def _server() -> ThreadingHTTPServer:
    handler = type("PromptToolHandler", (_PromptToolHandler,), {"requests": []})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


@pytest.mark.asyncio
async def test_prompt_tool_round_trip_over_http(tmp_path: Path) -> None:
    (tmp_path / "note.txt").write_text("hello from note\n", encoding="utf-8")
    server = _server()
    try:
        caps = ModelCapabilities(reasoning_levels=[], native_tools=False)
        cfg = SparkConfig()
        cfg.provider.name = "openai_compat"
        cfg.provider.model = "text-only"
        cfg.provider.base_url = f"http://127.0.0.1:{server.server_port}/v1"
        cfg.provider.capabilities = caps
        cfg.agent.approval = "full-auto"
        cfg.agent.max_tool_rounds = 4
        provider = OpenAICompatProvider(
            cfg.provider.base_url, "text-only", "sk-test", max_retries=0, capabilities=caps
        )
        store = SessionStore(tmp_path / "prompt-tool.db")
        sid = store.create_session(tmp_path, "text-only")
        ctx = ToolContext(sandbox=WorkdirSandbox(tmp_path), config=cfg)
        loop = AgentLoop(
            workdir=tmp_path,
            cfg=cfg,
            provider=provider,
            registry=ToolRegistry(ctx),
            store=store,
            session_id=sid,
        )

        events = await loop.run("read note.txt")
        requests = server.RequestHandlerClass.requests
        assert len(requests) == 2, requests
        assert "tools" not in requests[0]
        system = requests[0]["messages"][0]
        assert system["role"] == "system"
        assert "<tools>" in system["content"] and "read_file" in system["content"]
        assert any("<tool_response>" in str(m.get("content") or "") for m in requests[1]["messages"])
        assert any("hello from note" in str(m.get("content") or "") for m in requests[1]["messages"])
        assert any(event.type == "tool_end" and event.result is not None and event.result.ok for event in events)
        assert events[-1].type == "turn_end"
        assert events[-1].text == "the note says hello"
        messages = store.load_messages(sid)
        assert any(m.role == "tool" and "hello from note" in (m.content or "") for m in messages)
        assert messages[-1].role == "assistant" and "the note says hello" in (messages[-1].content or "")
    finally:
        server.shutdown()
        server.server_close()
