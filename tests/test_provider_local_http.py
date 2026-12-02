"""Local OpenAI-compatible endpoint contract tests.

These tests exercise the real LiteLLM path without an external provider: a
loopback HTTP server speaks the streaming chat-completions protocol. They guard
the hand-off between Spark's provider adapter and the wire format, including
usage frames and streamed tool-call argument aggregation.
"""

from __future__ import annotations

import asyncio
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from spark.models import ChatMessage
from spark.providers.openai_compat import OpenAICompatProvider


class _StreamingHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    frames: list[dict] = []
    requests: list[dict] = []

    def do_POST(self) -> None:  # noqa: N802 - http.server contract
        length = int(self.headers.get("content-length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        type(self).requests.append({"path": self.path, "body": body})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        for frame in type(self).frames:
            self.wfile.write(b"data: " + json.dumps(frame).encode() + b"\n\n")
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()

    def log_message(self, *args: object) -> None:
        pass


def _serve(frames: list[dict]) -> ThreadingHTTPServer:
    handler = type("StreamingHandler", (_StreamingHandler,), {"frames": frames, "requests": []})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def _chunk(delta: dict, finish_reason: str | None = None) -> dict:
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion.chunk",
        "created": 1,
        "model": "test-model",
        "choices": [{"index": 0, "delta": delta, "finish_reason": finish_reason}],
    }


def _stream(server: ThreadingHTTPServer, messages: list[ChatMessage], tools: list[dict]):
    provider = OpenAICompatProvider(
        f"http://127.0.0.1:{server.server_port}/v1", "test-model", "sk-test"
    )

    async def collect() -> list:
        return [delta async for delta in provider.stream(messages, tools, None)]

    return asyncio.run(collect())


def test_openai_compat_streams_text_usage_and_wire_format() -> None:
    frames = [
        _chunk({"role": "assistant", "content": "Hello"}),
        _chunk({"content": " world"}, "stop"),
        {
            "id": "chatcmpl-test",
            "object": "chat.completion.chunk",
            "created": 1,
            "model": "test-model",
            "choices": [],
            "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
        },
    ]
    server = _serve(frames)
    try:
        deltas = _stream(
            server,
            [ChatMessage(role="system", content="be brief"), ChatMessage(role="user", content="hi")],
            [],
        )
        handler = server.RequestHandlerClass
        assert handler.requests[0]["path"] == "/v1/chat/completions"
        assert handler.requests[0]["body"]["stream"] is True
        assert handler.requests[0]["body"]["messages"][0] == {"role": "system", "content": "be brief"}
        assert [(d.type, d.text) for d in deltas] == [
            ("text", "Hello"),
            ("text", " world"),
            ("end", None),
        ]
        assert deltas[-1].usage == {"prompt_tokens": 5, "completion_tokens": 2}
    finally:
        server.shutdown()
        server.server_close()


def test_openai_compat_aggregates_streamed_tool_arguments() -> None:
    frames = [
        _chunk(
            {
                "tool_calls": [
                    {
                        "index": 0,
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "write_file", "arguments": ""},
                    }
                ]
            }
        ),
        _chunk(
            {
                "tool_calls": [
                    {
                        "index": 0,
                        "function": {"arguments": '{"path":"mock-note.txt","content":"hello"}'},
                    }
                ]
            }
        ),
        _chunk({}, "tool_calls"),
    ]
    server = _serve(frames)
    try:
        deltas = _stream(server, [ChatMessage(role="user", content="write a note")], [{"type": "function"}])
        assert [d.type for d in deltas] == ["tool_call", "end"]
        call = deltas[0].tool_call
        assert call is not None
        assert call.id == "call_1"
        assert call.name == "write_file"
        assert call.arguments == {"path": "mock-note.txt", "content": "hello"}
    finally:
        server.shutdown()
        server.server_close()
