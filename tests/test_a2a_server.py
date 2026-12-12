"""A2A (Agent2Agent) protocol server — v1.0 SendMessage + v0.3 compatibility."""

from __future__ import annotations

import json
import threading
import time
import urllib.request
from pathlib import Path

import pytest

pytest.importorskip("a2a")

from spark.a2a_server import serve_a2a
from spark.config import SparkConfig


@pytest.fixture()
def a2a(tmp_path: Path):
    """起一个 mock 模式的 A2A server（系统随机端口），测完关闭。"""
    cfg = SparkConfig()
    cfg.provider.name = "mock"
    cfg.provider.model = "mock"
    cfg.agent.approval = "full-auto"
    workdir = tmp_path / "wd"
    workdir.mkdir()
    server, base_url = serve_a2a(workdir, cfg, host="127.0.0.1", port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while True:
        try:
            with urllib.request.urlopen(f"{base_url}/health", timeout=0.5) as resp:
                if resp.status == 200:
                    break
        except Exception:  # noqa: BLE001 - uvicorn not accepting yet
            if time.monotonic() > deadline:
                raise
            time.sleep(0.05)
    yield base_url, server
    server.shutdown()
    server.server_close()
    if hasattr(server, "a2a_state"):
        server.a2a_state.close()


def _get(base: str, path: str) -> dict:
    with urllib.request.urlopen(f"{base}{path}", timeout=10) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _post(base: str, payload: dict) -> dict:
    req = urllib.request.Request(
        f"{base}/",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def test_agent_card_discovery(a2a) -> None:
    base, _ = a2a
    card = _get(base, "/.well-known/agent-card.json")
    assert card["name"] == "spark"
    interfaces = card["supportedInterfaces"]
    assert interfaces[0]["url"] == base, "Agent Card URL 必须是真实绑定地址"
    assert interfaces[0]["protocolVersion"] == "1.0"
    assert card["capabilities"]["streaming"] is True
    assert card["skills"], "至少声明一个 skill"

    legacy = _get(base, "/agent.json")
    assert legacy["url"] == base
    assert legacy["protocolVersion"] == "0.3.0"
    assert legacy["capabilities"]["streaming"] is True


def test_v1_send_message(a2a) -> None:
    """v1.0 协议：Agent Card 与 JSON-RPC 1.0 走同一 SDK 合同。"""
    base, _ = a2a
    req = urllib.request.Request(
        f"{base}/",
        data=json.dumps(
            {
                "jsonrpc": "2.0",
                "id": "v1-1",
                "method": "SendMessage",
                "params": {
                    "message": {
                        "messageId": "v1-message",
                        "role": "ROLE_USER",
                        "parts": [{"text": "hello v1"}],
                    }
                },
            }
        ).encode("utf-8"),
        headers={"Content-Type": "application/json", "A2A-Version": "1.0"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    assert "error" not in body, body
    task = body["result"]["task"]
    assert task["status"]["state"] == "TASK_STATE_COMPLETED"
    assert task["artifacts"][0]["parts"][0]["text"]


def test_health_and_unknown_path(a2a) -> None:
    base, _ = a2a
    assert _get(base, "/health") == {"ok": True}
    with pytest.raises(urllib.error.HTTPError) as err:
        _get(base, "/nope")
    assert err.value.code == 404


def test_message_send_completes_with_artifact(a2a) -> None:
    base, _ = a2a
    resp = _post(
        base,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "message/send",
            "params": {
                "message": {
                    "role": "user",
                    "parts": [{"kind": "text", "text": "hello"}],
                    "messageId": "m-1",
                    "contextId": "ctx-a",
                }
            },
        },
    )
    assert "error" not in resp, resp
    task = resp["result"]
    assert task["kind"] == "task"
    assert task["status"]["state"] == "completed"
    assert task["contextId"] == "ctx-a"
    artifacts = task.get("artifacts") or []
    assert artifacts and artifacts[0]["parts"][0]["kind"] == "text"


def test_tasks_get_roundtrip(a2a) -> None:
    base, _ = a2a
    resp = _post(
        base,
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "message/send",
            "params": {
                "message": {
                    "role": "user",
                    "parts": [{"kind": "text", "text": "hello again"}],
                    "messageId": "m-2",
                }
            },
        },
    )
    assert resp["result"]["status"]["state"] == "completed"
    task_id = resp["result"]["id"]
    got = _post(
        base,
        {"jsonrpc": "2.0", "id": 3, "method": "tasks/get", "params": {"id": task_id}},
    )
    assert got["result"]["id"] == task_id
    assert got["result"]["status"]["state"] == "completed"


def test_tasks_get_unknown_task(a2a) -> None:
    base, _ = a2a
    resp = _post(
        base,
        {"jsonrpc": "2.0", "id": 4, "method": "tasks/get", "params": {"id": "ghost"}},
    )
    assert resp["error"]["code"] == -32001


def test_unsupported_push_capability_is_rejected(a2a) -> None:
    base, _ = a2a
    resp = _post(
        base,
        {
            "jsonrpc": "2.0",
            "id": 5,
            "method": "tasks/pushNotificationConfig/set",
            "params": {
                "taskId": "t-push",
                "pushNotificationConfig": {"url": "http://127.0.0.1/hook"},
            },
        },
    )
    assert resp["error"]["code"] == -32003
    assert "not supported" in resp["error"]["message"].lower()


def test_message_stream_sse_sequence(a2a) -> None:
    """message/stream：SSE 帧序 = working 状态 → artifact 增量 → completed 终态。"""
    base, _ = a2a
    req = urllib.request.Request(
        f"{base}/",
        data=json.dumps(
            {
                "jsonrpc": "2.0",
                "id": 10,
                "method": "message/stream",
                "params": {
                    "message": {
                        "role": "user",
                        "parts": [{"kind": "text", "text": "hello"}],
                        "messageId": "m-stream",
                        "contextId": "ctx-s",
                    }
                },
            }
        ).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    frames: list[dict] = []
    with urllib.request.urlopen(req, timeout=30) as resp:
        assert resp.headers.get("Content-Type", "").startswith("text/event-stream")
        for raw in resp:
            line = raw.decode("utf-8").strip()
            if line.startswith("data: "):
                frames.append(json.loads(line[len("data: ") :]))
    assert frames, "至少要有一帧"
    assert all(f["jsonrpc"] == "2.0" and f["id"] == 10 for f in frames)
    kinds = [f["result"]["kind"] for f in frames]
    assert kinds[0] == "task", "SDK 先下发初始 Task，再进入状态/工件事件"
    assert kinds[1] == "status-update"
    assert frames[1]["result"]["status"]["state"] == "working"
    assert frames[1]["result"]["final"] is False
    assert kinds[-1] == "status-update"
    assert frames[-1]["result"]["status"]["state"] == "completed"
    assert frames[-1]["result"]["final"] is True
    artifact_frames = [f["result"] for f in frames if f["result"]["kind"] == "artifact-update"]
    assert artifact_frames, "有文本就必须有 artifact 帧"
    assert artifact_frames[-1]["lastChunk"] is True
    assert artifact_frames[-1]["append"] is False, "终帧是全量替换帧"
    # 增量帧（非终帧）按序拼接 == 终帧的权威全文
    deltas = "".join(
        f["artifact"]["parts"][0]["text"]
        for f in artifact_frames[:-1]
        if f["artifact"]["parts"][0]["text"]
    )
    assert artifact_frames[-1]["artifact"]["parts"][0]["text"] == deltas


def test_message_stream_invalid_params_returns_json_error(a2a) -> None:
    base, _ = a2a
    req = urllib.request.Request(
        f"{base}/",
        data=json.dumps(
            {"jsonrpc": "2.0", "id": 11, "method": "message/stream", "params": {}}
        ).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        assert resp.headers.get("Content-Type", "").startswith("application/json")
        body = json.loads(resp.read().decode("utf-8"))
    assert body["error"]["code"] == -32602


def test_unknown_method_and_protocol_errors(a2a) -> None:
    base, _ = a2a
    assert _post(base, {"jsonrpc": "2.0", "id": 6, "method": "no/such"})["error"]["code"] == -32601
    assert _post(base, {"id": 7, "method": "ping"})["error"]["code"] == -32600
    # ping 正常返回空结果
    assert _post(base, {"jsonrpc": "2.0", "id": 8, "method": "ping"})["result"] == {}


def test_message_send_rejects_empty_text(a2a) -> None:
    base, _ = a2a
    resp = _post(
        base,
        {
            "jsonrpc": "2.0",
            "id": 9,
            "method": "message/send",
            "params": {
                "message": {
                    "role": "user",
                    "parts": [{"kind": "text", "text": "  "}],
                    "messageId": "m-empty",
                }
            },
        },
    )
    assert resp["error"]["code"] == -32602


def test_same_context_reuses_one_session(tmp_path: Path) -> None:
    """同一 contextId 复用同一会话；不同 contextId 各自独立。"""
    from spark.a2a_server import A2AState

    cfg = SparkConfig()
    cfg.provider.name = "mock"
    state = A2AState(tmp_path, cfg)
    try:
        first = state.session_for("c1")
        assert state.session_for("c1") is first
        state.session_for("c2")
        assert len(state._loops) == 2, "c1 两个请求必须复用一个会话"
    finally:
        state.close()
