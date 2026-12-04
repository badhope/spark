"""Thin client for the optional spark-exec Unix-socket backend."""

from __future__ import annotations

import json
import os
import socket
import uuid
from typing import Any

DEFAULT_SOCKET = "/run/spark/exec.sock"


def socket_path() -> str:
    return os.environ.get("SPARK_EXEC_SOCKET", DEFAULT_SOCKET)


def call(method: str, params: dict[str, Any], *, timeout: float = 10.0) -> dict[str, Any]:
    """Send one JSON-RPC request; raises OSError/RuntimeError on failure."""
    payload = json.dumps({"id": uuid.uuid4().hex, "method": method, "params": params})
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
        sock.settimeout(timeout)
        sock.connect(socket_path())
        sock.sendall((payload + "\n").encode())
        raw = sock.recv(1 << 20).decode()
    response = json.loads(raw)
    if "error" in response:
        raise RuntimeError(str(response["error"].get("message") or response["error"]))
    return response.get("result") or {}


def write_atomic(path: str, content: bytes) -> dict[str, Any]:
    return call("fs.write_atomic", {"path": path, "content": content.decode("utf-8")})
