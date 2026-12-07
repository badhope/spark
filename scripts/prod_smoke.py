#!/usr/bin/env python3
"""线上冒烟：正常场景 + 复杂场景 + 移动端入口。

只打真实部署（默认 https://spark.badhope.top），不碰本地。三件事：

1. 简单问答：SSE 信封、seq 单调、必定以 done 收尾。
2. 复杂任务：要求模型先跑一条 shell 再写一个文件，验证工具调用、
   审批挂起与恢复、以及流不中断。遇到 approval_request 自动 allow，
   模拟“人点了同意”。
3. 移动端：带 iPhone UA 拿首页，检查 viewport 与静态包可访问。

凭据走环境变量：SPARK_SMOKE_USER / SPARK_SMOKE_PASS / SPARK_SMOKE_BASE。
"""
from __future__ import annotations

import json
import os
import sys
import time

import requests

BASE = os.environ.get("SPARK_SMOKE_BASE", "https://spark.badhope.top").rstrip("/")
USER = os.environ.get("SPARK_SMOKE_USER", "")
PASS = os.environ.get("SPARK_SMOKE_PASS", "")
TIMEOUT = float(os.environ.get("SPARK_SMOKE_TIMEOUT", "240"))


def login() -> requests.Session:
    session = requests.Session()
    resp = session.post(
        f"{BASE}/api/auth/login", json={"username": USER, "password": PASS}, timeout=20
    )
    resp.raise_for_status()
    csrf = str((resp.json() or {}).get("csrf") or "")
    assert csrf, "login did not return a CSRF token"
    session.headers["X-Spark-CSRF"] = csrf
    return session


def _frames(resp) -> list[dict]:
    events: list[dict] = []
    for raw in resp.iter_lines(decode_unicode=True):
        if not raw:
            continue
        if raw.startswith(": "):
            continue
        if not raw.startswith("data: "):
            continue
        events.append(json.loads(raw[6:]))
    return events


def _approve_if_asked(session: requests.Session, event: dict) -> bool:
    if event.get("type") != "approval_request":
        return False
    sid = event.get("session_id") or ""
    body = {"session_id": sid, "decision": "allow", "reason": "prod smoke"}
    resp = session.post(f"{BASE}/api/approval", json=body, timeout=20)
    resp.raise_for_status()
    return True


def chat(session: requests.Session, prompt: str, *, auto_approve: bool = True) -> list[dict]:
    """跑一轮，边读边回审批；SSE 读不完就超时失败，绝不挂死。"""
    start = time.monotonic()
    events: list[dict] = []
    with session.post(
        f"{BASE}/api/chat/stream",
        json={"prompt": prompt},
        stream=True,
        timeout=(20, TIMEOUT),
    ) as resp:
        resp.raise_for_status()
        for raw in resp.iter_lines(decode_unicode=True):
            if not raw or raw.startswith(": "):
                continue
            if not raw.startswith("data: "):
                continue
            event = json.loads(raw[6:])
            events.append(event)
            if auto_approve and _approve_if_asked(session, event):
                continue
            if event.get("type") in {"done", "error"}:
                break
            if time.monotonic() - start > TIMEOUT:
                raise TimeoutError(f"stream exceeded {TIMEOUT}s")
    return events


def check_envelope(events: list[dict]) -> None:
    assert events, "no SSE events"
    assert events[-1]["type"] in {"done", "error"}, f"stream did not finish: {events[-1]}"
    seqs = [e.get("seq") for e in events if e.get("seq")]
    assert seqs == sorted(seqs) and len(seqs) == len(set(seqs)), f"seq not monotonic: {seqs}"
    assert all(e.get("v") == 1 for e in events), "missing v1 envelope"
    assert all(e.get("session_id") for e in events), "missing session_id"
    assert not any(e["type"] == "reset_required" for e in events), "replay ring reset on a fresh turn"


def normal(session: requests.Session) -> dict:
    events = chat(session, "只回复四个字：冒烟通过。不要调用任何工具。", auto_approve=False)
    check_envelope(events)
    text = "".join(e.get("text") or "" for e in events if e["type"] == "text_delta")
    assert text.strip(), "empty answer"
    assert events[-1]["type"] == "done", events[-1]
    return {"events": len(events), "text": text.strip()[:40]}


def complex_task(session: requests.Session) -> dict:
    prompt = (
        "请完成两步，不要解释："
        "1) 用 shell 运行 `uname -s` 并记住输出；"
        "2) 用写文件工具在当前工作目录创建 `smoke-<timestamp>.txt`，内容就是第 1 步的输出。"
        "最后一行只回 `OK`。".replace("<timestamp>", str(int(time.time())))
    )
    events = chat(session, prompt, auto_approve=True)
    check_envelope(events)
    kinds = [e["type"] for e in events]
    assert "tool_start" in kinds, f"model never called a tool: {kinds}"
    tools = [e.get("tool", {}).get("name") for e in events if e["type"] == "tool_start"]
    assert any(name in {"shell", "run_shell", "write_file", "create_file", "edit_file"} for name in tools), tools
    assert events[-1]["type"] == "done", events[-1]
    return {"events": len(events), "tools": tools}


def reconnect(session: requests.Session) -> dict:
    """断线重连：中途丢弃 SSE，再用 cursor 续上同一轮，必须补缺口并收尾。"""
    new = session.post(f"{BASE}/api/sessions/new", json={"isolated": True, "title": "smoke-reconnect"})
    new.raise_for_status()
    sid = str((new.json() or {}).get("session_id") or "")
    assert sid, "isolated session id missing"

    last_seq = 0
    with session.post(
        f"{BASE}/api/chat/stream",
        json={"prompt": "请分点列出三条关于代码评审的建议，每条一句话。", "session_id": sid},
        stream=True,
        timeout=(20, 60),
    ) as resp:
        resp.raise_for_status()
        opened = 0
        for raw in resp.iter_lines(decode_unicode=True):
            if not raw or raw.startswith(": ") or not raw.startswith("data: "):
                continue
            event = json.loads(raw[6:])
            last_seq = max(last_seq, int(event.get("seq") or 0))
            opened += 1
            if opened >= 4:
                break
    time.sleep(2)

    tailed: list[dict] = []
    deadline = time.monotonic() + 120
    with session.get(
        f"{BASE}/api/sessions/{sid}/stream", params={"after_seq": last_seq},
        stream=True, timeout=(10, 90),
    ) as resp:
        resp.raise_for_status()
        for raw in resp.iter_lines(decode_unicode=True):
            if not raw or raw.startswith(": ") or not raw.startswith("data: "):
                continue
            event = json.loads(raw[6:])
            tailed.append(event)
            if event.get("type") in {"done", "error"} or time.monotonic() > deadline:
                break
    assert tailed, "reconnect got no frames"
    assert not any(e["type"] == "reset_required" for e in tailed), "unexpected reset on in-window cursor"
    # 普通回合断线按设计会被取消（用户离开就不该继续烧 token）；
    # 审批挂起的回合才会留活口。两种情况都必须有明确终态，不能悬着。
    assert tailed[-1]["type"] in {"done", "turn_error"}, f"tail did not settle: {tailed[-1]}"
    seqs = [int(e.get("seq") or 0) for e in tailed]
    assert seqs == sorted(seqs), "tail seq not monotonic"

    # 关键回归：断线/取消之后同一会话必须还能正常开新回合，不能留下锁或脏状态。
    after = chat(session, "断线之后还能正常回答吗？只回复：能。", auto_approve=False)
    check_envelope(after)
    reply = "".join(e.get("text") or "" for e in after if e["type"] == "text_delta")
    assert "能" in reply, reply[:40]
    try:
        session.post(f"{BASE}/api/sessions/delete", json={"session_id": sid}).raise_for_status()
    except Exception:
        pass
    return {"session": sid, "resumed_from": last_seq, "frames": len(tailed)}


def mobile_entry(session: requests.Session) -> dict:
    ua = (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1"
    )
    resp = session.get(f"{BASE}/", headers={"User-Agent": ua}, timeout=20)
    resp.raise_for_status()
    html = resp.text
    assert 'name="viewport"' in html, "no viewport meta"
    assert "width=device-width" in html, "viewport not device-width"
    assets = [p for p in html.split('"') if p.startswith("/assets/") and p.endswith(".js")]
    assert assets, "no js asset in html"
    asset = session.get(f"{BASE}{assets[0]}", timeout=20)
    assert asset.status_code == 200 and len(asset.content) > 1000, "asset not served"
    return {"asset": assets[0], "bytes": len(asset.content)}


def main() -> int:
    if not USER or not PASS:
        print("missing SPARK_SMOKE_USER / SPARK_SMOKE_PASS", file=sys.stderr)
        return 2
    session = login()
    status = session.get(f"{BASE}/api/status", timeout=20).json()
    print("version:", status.get("version") or status.get("app_version") or "?")
    print("normal:", normal(session))
    print("complex:", complex_task(session))
    print("reconnect:", reconnect(session))
    print("mobile:", mobile_entry(session))
    print("SMOKE OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
