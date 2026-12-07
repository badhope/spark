"""前端静态资源服务：缺失的 assets 必须 404，不能拿 index.html 顶包。

历史行为是任何未命中的路径都回 index.html，包括 /assets/index-<旧哈希>.js。
浏览器会按 `text/html` 以 200 收到一段 HTML、再当 JS 解析，直接白屏；
配合 immutable 头还会把这个错误结果钉在缓存里，刷新都救不回来。
"""

from __future__ import annotations

import json
import socket
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

import pytest

from spark.config import SparkConfig
from spark.store import SessionStore
from spark.web.server import build_web_server


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _get(base: str, path: str) -> tuple[int, str]:
    req = urllib.request.Request(base + path, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.headers.get("Content-Type", "")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers.get("Content-Type", "")


@pytest.fixture()
def server(tmp_path: Path, monkeypatch):
    import spark.web.server as server_module

    monkeypatch.setattr(server_module, "save_config", lambda cfg: None)
    cfg = SparkConfig()
    cfg.provider.name = "mock"
    cfg.provider.model = "mock-model"
    store = SessionStore(tmp_path / "ui-serving.db")
    port = _free_port()
    srv, _state = build_web_server(
        workdir=tmp_path, cfg=cfg, store=store, host="127.0.0.1", port=port
    )
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    deadline = time.time() + 20
    while time.time() < deadline:
        try:
            _get(base, "/")
            break
        except (urllib.error.URLError, OSError):
            time.sleep(0.05)
    try:
        yield base
    finally:
        srv.shutdown()
        srv.server_close()
        store.close()


def test_missing_asset_is_404_not_html(server: str) -> None:
    status, ctype = _get(server, "/assets/index-DEADBEEF.js")
    assert status == 404
    assert "application/json" in ctype


def test_missing_static_file_is_404(server: str) -> None:
    status, _ = _get(server, "/icon-not-there.png")
    assert status == 404


def test_spa_route_still_falls_back_to_index(server: str) -> None:
    status, ctype = _get(server, "/sessions/abc123")
    assert status == 200
    assert "text/html" in ctype
