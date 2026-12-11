"""对话端点：非流式 /api/chat 与 SSE 流式 /api/chat/stream（含 /test slash）。

从单文件 ``_handlers.py`` 按域拆出，行为不变；导入路径经
``spark.web._handlers`` facade 保持稳定。
"""

from __future__ import annotations

import base64 as _b64mod
import json as _json
import logging
import socket
import threading
import time
import uuid
from dataclasses import dataclass
from typing import Any

from spark.memory.store import workspace_scope
from spark.models import ImageRef
from spark.providers.errors import classify_provider_error
from spark.slash import handle_test, parse_slash
from spark.web._handlers_auth import auth_principal
from spark.web._httpbase import HandlerBase
from spark.web._routing import _route_state
from spark.web.lease import lease_reject
from spark.web.sse import SSE_DISCONNECT_ERRORS, _SSESession
from spark.web.state import _generate_session_meta_async
from spark.web.utils import (
    _event_payload,
    inject_attachments,
    parse_attachments,
    prepare_attachments,
)

logger = logging.getLogger(__name__)


def _remember_turn_error(state, session_id: str, event) -> None:
    """Persist a structured error so it survives a page reload."""
    data = getattr(event, "data", None) or {}
    info = data.get("error") if isinstance(data, dict) else None
    if not isinstance(info, dict) or not info.get("code"):
        text = str(getattr(event, "text", "") or "").strip()
        if not text:
            return
        info = {
            "code": "turn_failed",
            "title": "请求未完成",
            "message": text,
            "hint": "可重试这次请求；如果重复失败，到「设置 → 模型」检查连接。",
            "retryable": True,
            "action": "retry",
        }
    try:
        state.store.set_session_error(session_id, info)
    except Exception:  # pragma: no cover - persistence is best effort
        logger.debug("persist session error failed", exc_info=True)


def _clear_session_error(state, session_id: str) -> None:
    try:
        state.store.set_session_error(session_id, None)
    except Exception:  # pragma: no cover - persistence is best effort
        logger.debug("clear session error failed", exc_info=True)


# Keep this aligned with the tools that actually exist in ToolRegistry:
# write_file / apply_patch / apply_edit / notebook_edit / git_commit. The old
# set named multi_edit and replace_in_file, which were never registered, while
# omitting apply_patch and notebook_edit — so real file edits could skip the
# ledger entirely.
_AUTO_LEDGER_TOOLS = {
    "write_file",
    "apply_patch",
    "apply_edit",
    "notebook_edit",
    "git_commit",
}


def _maybe_auto_ledger(
    state,
    session_id: str,
    prompt: str,
    summary: str,
    mutated: bool,
    failed: bool = False,
    since_id: int = 0,
) -> None:
    """A chat turn that changed the workspace earns a ledger entry automatically.

    Read-only conversations should not spam the ledger; the "build this ledger"
    button remains for those. A mutating turn is different: the user should not
    have to remember an extra click to get a reviewable delivery.
    """
    if not mutated:
        return
    try:
        from spark.workbench import build_delivery

        build_delivery(
            state.store,
            session_id,
            state.cfg,
            title=(prompt.strip().splitlines()[0] if prompt.strip() else "Chat delivery")[:120],
            status="rejected" if failed else "review",
            summary=(summary or "")[:500],
            workdir=str(state.workdir),
            since_id=since_id,
        )
    except Exception:  # noqa: BLE001 - ledger must never break the reply
        logger.debug("chat auto delivery ledger write failed", exc_info=True)


def _handle_chat(handler: HandlerBase, body: dict) -> None:
    state = _route_state(handler)
    prompt = str(body.get("prompt") or "").strip()
    attachments = parse_attachments(body.get("attachments"))
    if not prompt and not attachments:
        handler._json(400, {"error": "prompt required"})
        return
    owner = str((auth_principal(handler) or {}).get("owner_id") or "admin")
    if owner != "admin" and prompt.startswith("/"):
        handler._json(403, {"error": "slash commands are not available to this account"})
        return
    runtime = state.current_runtime_for(owner)
    if runtime is None or runtime.loop is None:
        handler._json(500, {"error": "agent not ready"})
        return
    denied = lease_reject(
        handler,
        runtime,
        acquire=True,
        takeover=bool(body.get("takeover")),
    )
    if denied is not None:
        handler._json(denied["status"], denied["body"])
        return
    attachments = prepare_attachments(state.workdir, runtime.session_id, attachments)
    slash = parse_slash(prompt)
    if slash is not None and slash.name != "test":
        # 非流式端点的 plan/build/side/goal：鸭子类型一个 Sink 复用流式分发。
        class _Sink:
            def __init__(self) -> None:
                self.events: list[dict] = []

            def submit_payload(self, payload: dict) -> bool:
                self.events.append(payload)
                return True

            def finish(self) -> bool:
                return True

        sink = _Sink()
        if _dispatch_slash(state, sink, slash):  # type: ignore[arg-type]
            handler._json(200, {"events": sink.events})
            return
    if slash is None:
        issue = state.model_preflight(runtime.loop)
        if issue is not None:
            state.store.set_session_error(runtime.session_id, issue.to_dict())
            handler._json(503, {"error": issue.text, "diagnostic": issue.to_dict()})
            return
    ledger_since = state.store.latest_tool_event_id(runtime.session_id)
    try:
        with runtime.turn_lock:
            # Drive the turn on the captured runtime loop: switching sessions
            # only moves the current pointer, and a per-request asyncio.run()
            # would break the durable checkpointer's loop affinity.
            events = list(runtime.loop.iter_turn_sync(inject_attachments(prompt, attachments)))
    except Exception as exc:  # aqg: top-level boundary
        info = classify_provider_error(exc, state.cfg, live_provider=runtime.loop.provider)
        state.store.set_session_error(runtime.session_id, info.to_dict())
        handler._json(500, {"error": info.text, "diagnostic": info.to_dict()})
        return
    mutated = False
    failed = False
    turn_text = ""
    for event in events:
        kind = getattr(event, "type", "")
        if kind == "turn_error":
            failed = True
            _remember_turn_error(state, runtime.session_id, event)
        elif kind == "turn_end":
            turn_text = getattr(event, "text", "") or turn_text
        elif kind == "tool_end":
            tool = getattr(getattr(event, "tool_call", None), "name", "")
            if tool in _AUTO_LEDGER_TOOLS:
                mutated = True
    _maybe_auto_ledger(
        state, runtime.session_id, prompt, turn_text, mutated, failed, since_id=ledger_since
    )
    handler._json(200, {"events": [_event_payload(e) for e in events]})


def _parse_image_payloads(body: dict) -> list[dict]:
    """校验并收集 data:image/ base64 项；非法项记 debug 日志后跳过。"""
    images: list[dict] = []
    for item in body.get("images") or []:
        if not isinstance(item, str) or not item.startswith("data:image/"):
            continue
        try:
            head, _, b64part = item.partition(",")
            media_type = (
                head.removeprefix("data:").split(";")[0] or "image/png"
            )
            _b64mod.b64decode(b64part, validate=True)
            images.append({"media_type": media_type, "data": b64part})
        except Exception:  # aqg: top-level boundary
            logger.debug("图片 base64 校验失败，跳过该项", exc_info=True)
            continue
    return images


def _send_sse_headers(handler: HandlerBase) -> bool:
    """写出 SSE 响应头；客户端已断开时返回 False。"""
    try:
        handler.send_response(200)
        handler.send_header("Content-Type", "text/event-stream; charset=utf-8")
        handler.send_header("Cache-Control", "no-store")
        handler.send_header("Connection", "close")
        handler.end_headers()
    except SSE_DISCONNECT_ERRORS:
        handler.close_connection = True
        return False
    return True


def _run_test_slash(state, stream: _SSESession, slash) -> tuple[object | None, bool]:
    """执行 /test；返回 (slash_result, fatal)。fatal=True 表示流已收尾，调用方直接返回。"""
    if not stream.submit_payload(
        {"type": "text_delta", "text": "⏳ 正在运行测试…\n"}
    ):
        return None, True
    try:
        return handle_test(state.sandbox, slash.args), False
    except Exception as exc:  # noqa: BLE001 — slash 失败不拖垮整条 SSE  # aqg: top-level boundary
        logger.warning("/test 执行失败: %s", exc, exc_info=True)
        stream.submit_payload(
            {"type": "turn_error", "text": f"/test 执行失败: {exc}"}
        )
        stream.finish()
        return None, True


def _set_agent_mode(state, mode: str) -> str:
    """/plan /build 共用核心：会话内切换只读计划档 / 回到构建档。

    不突变 cfg（与审批档案同一 override 机制）；/build 会重新套用审批档案，
    使被 /plan 临时压制的档案恢复。返回生效模式名。
    """
    loop = state.loop
    if loop is None:
        return str(state.cfg.agent.approval)
    if mode == "plan":
        loop._approval_override = "plan-only"
    else:
        loop._approval_override = None
        try:
            loop._apply_approval_profile(state.cfg)
        except Exception:  # noqa: BLE001 — 档案缺失不应让 /build 失败
            logger.debug("/build 重套审批档案失败", exc_info=True)
        # An explicit per-session choice is more specific than a global profile;
        # /build must restore it instead of silently resetting to the baseline.
        runtime = state.current_runtime
        if runtime is not None and runtime.approval_mode:
            loop._approval_override = runtime.approval_mode
    return state._effective_approval()


def _run_mode_slash(state, stream: _SSESession, slash) -> bool:
    """/plan /build：切换 agent 档位；返回 True 表示流已收尾（fatal）。"""
    effective = _set_agent_mode(state, slash.name)
    label = (
        "🧭 已切换到 **plan 模式**（只读探索：写操作与命令将被拒绝，`/build` 返回）"
        if slash.name == "plan"
        else "🔨 已切换到 **build 模式**（恢复常规审批）"
    )
    stream.submit_payload(
        {
            "type": "approval_changed",
            "data": {
                "approval": effective,
                "base": state.cfg.agent.approval,
                "mode": slash.name,
                "label": label,
            },
        }
    )
    stream.finish()
    return True


def _recent_user_context(state, limit: int = 3) -> str:
    """侧聊的极简上下文：主对话最近几条用户消息（只读，不进侧聊历史）。"""
    try:
        rows = state.store.list_messages(state.session_id) or []
    except Exception:  # noqa: BLE001 — 上下文取不到就让侧聊裸答
        return ""
    users = [
        str(r.get("content") or "")[:400]
        for r in rows
        if r.get("role") == "user" and r.get("content")
    ]
    return "\n".join(f"- {u}" for u in users[-limit:])


def _run_side_slash(state, stream: _SSESession, slash) -> bool:
    """/side <问题>：辅助模型一次性作答，不污染主对话历史。fatal 收尾。"""
    from spark.providers.auxiliary import chat_once
    from spark.web.state import run_coroutine_sync

    question = slash.args.strip()
    if not question:
        stream.submit_payload(
            {"type": "turn_error", "text": "用法：`/side <问题>`（一次性旁支提问，不打断主对话）"}
        )
        stream.finish()
        return True
    provider = state.cfg.provider
    model = getattr(provider, "small_model", "") or provider.model
    api_key = provider.api_key or ""
    base_url = provider.base_url.rstrip("/")
    if provider.name == "mock" or (provider.name == "openai_compat" and not api_key):
        stream.submit_payload(
            {
                "type": "side_answer",
                "data": {
                    "question": question,
                    "answer": "（demo 模式）侧聊需要已配置的真实模型端点——主对话可继续用 mock。",
                    "model": "mock",
                    "ok": False,
                },
            }
        )
        stream.finish()
        return True
    context = _recent_user_context(state)
    system = (
        "你是编码会话的旁支助手（side channel）。用用户语言简洁回答，"
        "不要执行任何工具。以下是目前主对话里用户提过的请求，仅作背景参考：\n"
        f"{context or '（暂无）'}"
    )
    try:
        answer = run_coroutine_sync(
            chat_once(
                base_url=base_url,
                api_key=api_key,
                model=model,
                system=system,
                user=question,
                max_tokens=1500,
            ),
            timeout=90.0,
        )
        ok = bool(answer.strip())
    except Exception as exc:  # noqa: BLE001 — 侧聊失败不影响主对话
        logger.warning("/side 调用失败: %s", exc, exc_info=True)
        answer = f"侧聊调用失败：{exc}"
        ok = False
    stream.submit_payload(
        {
            "type": "side_answer",
            "data": {"question": question, "answer": answer, "model": model, "ok": ok},
        }
    )
    stream.finish()
    return True


def _run_goal_slash(state, stream: _SSESession, slash) -> bool:
    """/goal：设立/查看/收尾长程目标；返回 True 表示流已收尾。"""
    import time as _time

    store = state.store
    args = slash.args.strip()
    sub, _, rest = args.partition(" ")
    sub = (sub or "status").lower()
    if sub in ("status", ""):
        goal = store.get_active_goal(state.session_id)
        payload = {"type": "goal_status", "data": {"goal": goal}}
        stream.submit_payload(payload)
        stream.finish()
        return True
    if sub == "cancel":
        goal = store.get_active_goal(state.session_id)
        if goal:
            store.close_goal(goal["id"], "cancelled")
            stream.submit_payload(
                {
                    "type": "goal_status",
                    "data": {"goal": {**goal, "status": "cancelled"}},
                }
            )
        else:
            stream.submit_payload(
                {"type": "text_delta", "text": "当前会话没有活跃目标。"}
            )
        stream.finish()
        return True
    if sub == "done":
        goal = store.get_active_goal(state.session_id)
        if goal:
            store.close_goal(goal["id"], "done")
            stream.submit_payload(
                {"type": "goal_status", "data": {"goal": {**goal, "status": "done"}}}
            )
        else:
            stream.submit_payload(
                {"type": "text_delta", "text": "当前会话没有活跃目标。"}
            )
        stream.finish()
        return True
    # /goal <objective>：设立目标（同一会话同时只允许一个活跃目标）
    objective = args.strip()
    if not objective:
        stream.submit_payload(
            {"type": "text_delta", "text": "用法：`/goal <目标>` · `/goal status` · `/goal done` · `/goal cancel`"}
        )
        stream.finish()
        return True
    existing = store.get_active_goal(state.session_id)
    if existing:
        stream.submit_payload(
            {
                "type": "text_delta",
                "text": f"已有活跃目标：{existing['objective']}\n先 `/goal done` 或 `/goal cancel` 再设立新目标。",
            }
        )
        stream.finish()
        return True
    goal = store.upsert_goal(
        {
            "id": f"goal-{int(_time.time() * 1000)}",
            "session_id": state.session_id,
            "objective": objective,
            "status": "active",
            "checklist": [],
            "note": "",
        }
    )
    stream.submit_payload(
        {
            "type": "goal_status",
            "data": {
                "goal": goal,
                "label": "🎯 目标已设立——agent 每回合会收到目标契约（目标/证据/验收），"
                "并用 goal_update 工具回报进展；完成需附证据。",
            },
        }
    )
    stream.finish()
    return True


def _run_compact_slash(state, stream: _SSESession, slash) -> bool:
    """/compact [focus]：手动压缩旧历史，不启动模型回合。"""
    runtime = state.current_runtime
    if runtime is None or runtime.loop is None:
        stream.submit_payload({"type": "turn_error", "text": "agent 尚未就绪，无法压缩上下文"})
        stream.finish()
        return True
    loop = runtime.loop
    if getattr(stream, "disconnected", False):
        return True
    keep = max(2, int(state.cfg.context.keep_recent_messages))
    if len(loop.history) <= keep:
        message = "当前对话太短，还没有可压缩的旧历史。"
        stream.submit_payload({"type": "text_delta", "text": message + "\n"})
        stream.submit_payload({"type": "turn_end", "text": message})
        stream.finish()
        return True
    if runtime.busy or not runtime.turn_lock.acquire(blocking=False):
        stream.submit_payload(
            {"type": "turn_error", "text": "当前有回合正在运行，请等它结束后再 /compact。"}
        )
        stream.finish()
        return True

    runtime.busy = True
    started = time.monotonic()
    try:
        from spark.asyncutil import run_coroutine_sync

        stream.submit_payload({"type": "text_delta", "text": "⏳ 正在压缩上下文…\n"})
        compacted = run_coroutine_sync(
            loop._maybe_compact(
                force=True,
                focus=slash.args,
                trigger="manual",
            ),
            timeout=180,
        )
        if not compacted:
            message = "当前没有可压缩的历史，或压缩未产生摘要；上下文保持不变。"
            stream.submit_payload({"type": "text_delta", "text": message + "\n"})
            stream.submit_payload({"type": "turn_end", "text": message})
            stream.finish()
            return True

        duration_ms = max(0, int((time.monotonic() - started) * 1000))
        data = {**compacted, "duration_ms": duration_ms}
        stream.submit_payload({"type": "compaction", "data": data})
        focus = (slash.args or "").strip()
        message = (
            f"已压缩上下文：{compacted['before_tokens']} → "
            f"{compacted['after_tokens']} tokens，摘要 "
            f"{compacted['summarized_messages']} 条消息"
            + (f"；保留重点：{focus}" if focus else "")
            + "。"
        )
        stream.submit_payload({"type": "text_delta", "text": message + "\n"})
        stream.submit_payload({"type": "turn_end", "text": message})
        stream.finish()
        return True
    except Exception as exc:  # noqa: BLE001 — slash 失败不拖垮 SSE
        logger.warning("/compact 执行失败: %s", exc, exc_info=True)
        message = f"/compact 执行失败：{exc}"
        stream.submit_payload({"type": "turn_error", "text": message})
        stream.finish()
        return True
    finally:
        runtime.busy = False
        runtime.turn_lock.release()


def _dispatch_slash(state, stream: _SSESession, slash) -> bool:
    """/test 之外的内置 slash 分发；返回 True 表示已收尾（调用方直接 return）。"""
    if slash.name in ("plan", "build"):
        return _run_mode_slash(state, stream, slash)
    if slash.name == "side":
        return _run_side_slash(state, stream, slash)
    if slash.name == "goal":
        return _run_goal_slash(state, stream, slash)
    if slash.name == "compact":
        return _run_compact_slash(state, stream, slash)
    return False


def _expand_turn_prompt(state, prompt: str) -> str:
    """H5：自定义命令展开（.spark/commands/*.md）；展开失败回落原文。"""
    from spark.slash import expand_command

    try:
        expanded = expand_command(str(state.sandbox.root), prompt)
    except Exception:  # aqg: top-level boundary
        logger.debug("自定义命令展开失败", exc_info=True)
        return prompt
    return expanded or prompt


def _dispatch_turn(
    state,
    runtime,
    stream: _SSESession,
    turn_loop,
    turn_prompt: str,
    image_refs,
    slash_result,
    collect_event,
    web_enabled: bool,
    reset_seq: bool = True,
) -> None:
    """串行执行本轮对话；断连在取锁前后各查一次，退出时复位 busy 与工具门。

    ``reset_seq=False`` 用于同一 SSE 流里的 Goal 自动续跑：序号必须连续，
    不能把第二个回合重置回 0，否则前端 replay/重连会错位。
    """
    if stream.disconnected:
        return
    # 同一会话的回合必须串行；并发提交直接 409 语义的 turn_error，
    # 不排队——排队会让第二个标签页静默等上几分钟，比明确拒绝更糟。
    if not runtime.turn_lock.acquire(blocking=False):
        stream.submit_payload(
            {
                "type": "turn_error",
                "code": "session_busy",
                "text": "这个会话还有一轮回复没结束；等它跑完，或新开一个会话再发。",
            }
        )
        stream.finish()
        return
    try:
        if stream.disconnected:
            return
        if turn_loop is not runtime.loop:
            stream.submit_payload({"type": "turn_error", "text": "settings changed; retry the request"})
            return
        runtime.busy = True
        # A new attempt supersedes the previous failure; a fresh error event
        # will re-populate this if the attempt still cannot reach the model.
        _clear_session_error(state, runtime.session_id)
        # Allocate the sequence base under the lock: a second queued request
        # must not share the first turn's numbers in the replay ring.
        if reset_seq:
            stream.set_start_seq(runtime.next_seq_start())
        # Always apply the per-turn gate. It used to be skipped whenever a
        # tool_allowlist was active, so the switch silently did nothing for
        # users running an approval profile with a tool whitelist.
        turn_loop.registry.disabled_tools = (
            set() if web_enabled else {"web_search", "web_fetch"}
        )
        disconnected = False

        def emit(event) -> None:
            """Record every event even after the browser drops the SSE socket.

            A reload during approval must leave a resumable turn: the replay
            ring keeps the post-approval tool/result frames for the next
            ``/sessions/{id}/stream`` connection instead of truncating the
            turn at the first failed write.
            """
            nonlocal disconnected
            collect_event(event)
            if not stream.submit(event):
                disconnected = True

        try:
            if slash_result is not None:
                stream.submit_payload(
                    {"type": "text_delta", "text": slash_result.summary + "\n"}
                )
                if slash_result.ok or not slash_result.feedback:
                    stream.submit_payload(
                        {"type": "turn_end", "text": slash_result.summary}
                    )
                else:
                    # 回灌失败输出给 agent loop，让其读 traceback 自行修正
                    for event in turn_loop.iter_turn_sync(
                        slash_result.feedback, images=None
                    ):
                        emit(event)
                    stream.submit_payload(
                        {"type": "turn_end", "text": slash_result.summary}
                    )
            else:
                for event in turn_loop.iter_turn_sync(
                    turn_prompt, images=image_refs
                ):
                    emit(event)
        finally:
            runtime.busy = False
            turn_loop.registry.disabled_tools = set()
    finally:
        runtime.turn_lock.release()


def _stream_failure_exit(
    stream: _SSESession,
    exc: Exception,
    cancel_turn,
    *,
    cancel_on_disconnect: bool,
    state=None,
    session_id: str = "",
    live_provider=None,
) -> None:
    """异常/断连收尾：已断连→abort（可选取消本轮）；否则回灌结构化错误。"""
    if stream.disconnected:
        if cancel_on_disconnect:
            cancel_turn()
        stream.abort()
        return
    info = None
    if state is not None:
        info = classify_provider_error(exc, state.cfg, live_provider=live_provider)
        try:
            state.store.set_session_error(session_id, info.to_dict())
        except Exception:  # pragma: no cover - best effort
            logger.debug("persist stream error failed", exc_info=True)
    payload: dict = {"type": "turn_error", "text": info.text if info else str(exc)}
    if info is not None:
        payload["data"] = {"error": info.to_dict()}
    if stream.submit_payload(payload):
        stream.finish()
    else:
        stream.abort()


def _memory_recording_enabled(cfg) -> bool:
    """Fact extraction and procedure capture are independent switches."""
    memory = cfg.memory
    return bool(
        memory.enabled
        and (memory.auto_extract or getattr(memory, "procedure_enabled", False))
        and cfg.provider.name != "mock"
    )


def _spawn_memory_recorder(
    state,
    prompt: str,
    turn_text: str,
    tool_summary: str,
    *,
    tool_trace: list[dict] | None = None,
    turn_ok: bool = True,
    session_id: str | None = None,
) -> None:
    """记忆抽取在后台线程执行，失败只告警。"""
    sid = str(session_id or state.session_id or "")
    runtime = state.runtime_for(sid)
    if runtime is not None and getattr(runtime, "role", "admin") == "member":
        # Long-term memory is process-global in this version. A member's chat
        # must not read or write the administrator's memory store.
        return
    if state.memory is None or not _memory_recording_enabled(state.cfg):
        return

    def run_memory() -> None:
        try:
            state.memory.record_turn(
                user_text=prompt,
                assistant_text=turn_text,
                tool_summary=tool_summary,
                tool_trace=tool_trace,
                turn_ok=turn_ok,
                session_id=sid,
                scope=workspace_scope(state.workdir),
            )
        except Exception:  # aqg: top-level boundary
            logger.warning("SSE 后台 memory 写入失败", exc_info=True)

    threading.Thread(target=run_memory, daemon=True).start()


@dataclass
class _ChatRequest:
    prompt: str
    attachments: list
    runtime: Any
    image_refs: list[ImageRef] | None
    turn_session_id: str


def _prepare_chat_request(
    state, handler: HandlerBase, body: dict
) -> tuple[_ChatRequest | None, tuple[int, dict] | None]:
    """Resolve prompt/runtime/lease before opening the SSE stream."""
    prompt = str(body.get("prompt") or "").strip()
    attachments = parse_attachments(body.get("attachments"))
    if not prompt and not body.get("images") and not attachments:
        return None, (400, {"error": "prompt required"})
    requested_session = str(body.get("session_id") or "").strip()
    owner = str((auth_principal(handler) or {}).get("owner_id") or "admin")
    if owner != "admin" and prompt.startswith("/"):
        return None, (403, {"error": "slash commands are not available to this account"})
    runtime = state.runtime_for_account(owner, requested_session or None)
    if requested_session and runtime is None:
        return None, (404, {"error": "unknown session"})
    if runtime is None or runtime.loop is None:
        return None, (500, {"error": "agent not ready"})
    denied = lease_reject(
        handler,
        runtime,
        acquire=True,
        takeover=bool(body.get("takeover")),
    )
    if denied is not None:
        return None, (denied["status"], denied["body"])

    turn_session_id = runtime.session_id
    attachments = prepare_attachments(state.workdir, turn_session_id, attachments)
    images = _parse_image_payloads(body)
    image_refs = [ImageRef.model_validate(item) for item in images] or None
    if not prompt and image_refs:
        prompt = "请分析这些图片。"
    return (
        _ChatRequest(
            prompt=prompt,
            attachments=attachments,
            runtime=runtime,
            image_refs=image_refs,
            turn_session_id=turn_session_id,
        ),
        None,
    )


def _run_goal_auto_turns(
    state,
    runtime,
    stream,
    turn_loop,
    collect_event,
    body: dict,
    slash_result,
    memory_collector: dict,
) -> None:
    """Continue the same SSE stream while an active goal remains unfinished."""
    auto_turns = (
        max(0, min(int(getattr(state.cfg.agent, "goal_auto_turns", 0) or 0), 20))
        if slash_result is None
        else 0
    )
    auto_turn = 0
    while (
        auto_turn < auto_turns
        and not stream.disconnected
        and not memory_collector["failed"]
    ):
        goal = state.store.get_active_goal(runtime.session_id)
        if not goal:
            break
        auto_turn += 1
        if not stream.submit_payload(
            {
                "type": "goal_auto_continue",
                "data": {
                    "turn": auto_turn,
                    "max": auto_turns,
                    "goal": {
                        "id": goal.get("id"),
                        "objective": goal.get("objective"),
                    },
                },
            }
        ):
            break
        _dispatch_turn(
            state, runtime, stream, turn_loop, _GOAL_AUTO_PROMPT, None, None,
            collect_event, bool(body.get("web_search", True)), reset_seq=False,
        )


def _finalize_stream_turn(
    state,
    stream,
    request: _ChatRequest,
    memory_collector: dict,
    ledger_since: int,
) -> None:
    if not stream.finish():
        return
    turn_text = memory_collector["text"]
    if turn_text:
        _generate_session_meta_async(
            state, request.prompt, turn_text, session_id=request.turn_session_id
        )
    _spawn_memory_recorder(
        state,
        request.prompt,
        turn_text,
        " | ".join(memory_collector["tools"]),
        tool_trace=memory_collector.get("tool_trace", []),
        turn_ok=not memory_collector["failed"],
        session_id=request.turn_session_id,
    )
    _maybe_auto_ledger(
        state,
        request.turn_session_id,
        request.prompt,
        turn_text,
        bool(memory_collector["mutated"]),
        bool(memory_collector["failed"]),
        since_id=ledger_since,
    )


def _open_chat_stream(
    state, handler: HandlerBase, request: _ChatRequest
) -> tuple[_SSESession, Any]:
    """打开 SSE 通道并返回流对象与断线取消回调。

    拆出这一段的唯一理由是它把三个闭包（关连接、脱敏密钥集、断线取消）
    绑在同一个作用域里；留在主流程里会让主流程变成 170 行的"什么都不做
    但什么都要看"的函数。
    """
    runtime = request.runtime
    turn_loop = runtime.loop
    approver = runtime.approver

    def close_stream() -> None:
        handler.close_connection = True
        connection = getattr(handler, "connection", None)
        if connection is None:
            return
        try:
            connection.shutdown(socket.SHUT_RDWR)
        except SSE_DISCONNECT_ERRORS:
            try:
                connection.close()
            except SSE_DISCONNECT_ERRORS:
                pass

    def _sse_secrets() -> tuple[str, ...]:
        """SSE 出口脱敏用的已知密钥集（控制令牌 + 模型 API Key）。"""
        api_key = ""
        try:
            api_key = state.cfg.provider.api_key or ""
        except AttributeError:
            pass
        token = getattr(state, "control_token", "") or ""
        return tuple(s for s in (token, api_key) if s)

    def cancel_turn() -> None:
        # 浏览器刷新会关掉 SSE socket，但审批/提问的挂起属于会话运行时，
        # 必须活过断线：保留回合，让 /api/sessions/{id}/pending 能重建卡片，
        # 下一次流直接挂到同一回合。普通回合断线照旧取消。
        if (approver is not None and approver.pending) or runtime.question_bridge.pending:
            return
        if turn_loop is not None:
            turn_loop.cancel()
        if approver is not None:
            approver.cancel()
        # ask_user 挂起时断开/取消：不唤醒 asker，turn 协程最长要空等
        # 600s 超时才能退出（loop.cancelled 只在 llm 回合检查）。
        runtime.question_bridge.cancel()

    stream = _SSESession(
        handler.wfile,
        connection=handler.connection,
        on_disconnect=cancel_turn,
        close_connection=close_stream,
        secrets=_sse_secrets(),
        session_id=request.turn_session_id,
        turn_id=f"turn-{uuid.uuid4().hex[:12]}",
        start_seq=runtime.next_seq_start(),
        on_event=runtime.record_event,
    )
    stream.start()
    return stream, cancel_turn


def _make_event_collector(state, session_id: str, memory_collector: dict):
    """收集回合事件：文本、工具摘要、错误持久化、审批推送。"""

    def collect_event(event) -> None:
        if event.type == "text_delta" and event.text:
            memory_collector["text"] += event.text
        elif event.type == "turn_end":
            if event.text:
                memory_collector["text"] = event.text
            _clear_session_error(state, session_id)
        elif event.type == "turn_error":
            memory_collector["failed"] = True
            _remember_turn_error(state, session_id, event)
        elif event.type == "approval_needed" and event.approval is not None:
            # 手机多半锁屏，只靠 SSE 唤不醒它；推送是尽力而为，绝不阻塞回合。
            push = getattr(state, "push", None)
            if push is not None:
                try:
                    push.notify(
                        "approval",
                        "Spark 等待审批",
                        event.approval.summary or "有一个工具调用需要你确认",
                        url="/#approval",
                        tag="spark-approval",
                    )
                except Exception:  # noqa: BLE001 - notification must not break the turn
                    logger.debug("approval push skipped", exc_info=True)
        elif event.type == "tool_end" and event.tool_call:
            if event.tool_call.name in _AUTO_LEDGER_TOOLS:
                memory_collector["mutated"] = True
            memory_collector["tools"].append(
                f"{event.tool_call.name}: {_json.dumps(event.result.payload if event.result else {}, ensure_ascii=False)[:200]}"
            )
            memory_collector.setdefault("tool_trace", []).append(
                {
                    "name": event.tool_call.name,
                    "arguments": event.tool_call.arguments,
                    "ok": bool(event.result.ok) if event.result else False,
                }
            )

    return collect_event


def _run_slash_gate(state, stream, request: _ChatRequest, turn_loop) -> tuple[Any, bool]:
    """Slash 命令与模型预检。返回 (slash_result, 是否已收尾)。"""
    # P1-3：后端识别原始 "/test ..." 文本（前端最小实现=直接发送原始 slash），
    # 跑仓库测试；失败时把含 traceback 的输出回灌进同一 agent loop 修正。
    slash = parse_slash(request.prompt)
    slash_result = None
    if slash is not None and slash.name == "test":
        slash_result, fatal = _run_test_slash(state, stream, slash)
        if fatal:
            return None, True
    elif slash is not None and _dispatch_slash(state, stream, slash):
        return None, True

    # 配置类失败在任何网络请求之前就可以判定。这里直接给出可执行的诊断，
    # 而不是让 MockProvider 回答（看起来像真回复）或抛出原始重试。
    if slash is None or slash_result is not None:
        issue = state.model_preflight(turn_loop)
        if issue is not None:
            state.store.set_session_error(request.turn_session_id, issue.to_dict())
            stream.submit_payload(
                {
                    "type": "turn_error",
                    "text": issue.text,
                    "data": {"error": issue.to_dict()},
                }
            )
            stream.finish()
            return None, True
    return slash_result, False


def _handle_chat_stream(handler: HandlerBase, body: dict) -> None:
    state = _route_state(handler)
    request, rejection = _prepare_chat_request(state, handler, body)
    if rejection is not None:
        status, payload = rejection
        handler._json(status, payload)
        return
    assert request is not None
    if not _send_sse_headers(handler):
        return

    runtime = request.runtime
    turn_loop = runtime.loop
    stream, cancel_turn = _open_chat_stream(state, handler, request)
    memory_collector: dict = {
        "text": "", "tools": [], "tool_trace": [], "mutated": False, "failed": False,
    }
    collect_event = _make_event_collector(state, request.turn_session_id, memory_collector)

    slash_result, finished = _run_slash_gate(state, stream, request, turn_loop)
    if finished:
        return

    turn_prompt = inject_attachments(_expand_turn_prompt(state, request.prompt), request.attachments)
    ledger_since = state.store.latest_tool_event_id(request.turn_session_id)

    try:
        _dispatch_turn(
            state, runtime, stream, turn_loop, turn_prompt, request.image_refs, slash_result,
            collect_event, bool(body.get("web_search", True)),
        )
        _run_goal_auto_turns(
            state, runtime, stream, turn_loop, collect_event, body, slash_result,
            memory_collector,
        )
        if stream.disconnected:
            return
        _finalize_stream_turn(
            state, stream, request, memory_collector, ledger_since
        )
    except SSE_DISCONNECT_ERRORS as exc:
        _stream_failure_exit(
            stream,
            exc,
            cancel_turn,
            cancel_on_disconnect=True,
            state=state,
            session_id=request.turn_session_id,
            live_provider=turn_loop.provider,
        )
    except Exception as exc:  # aqg: top-level boundary
        _stream_failure_exit(
            stream,
            exc,
            cancel_turn,
            cancel_on_disconnect=False,
            state=state,
            session_id=request.turn_session_id,
            live_provider=turn_loop.provider,
        )
    finally:
        if stream.disconnected:
            stream.abort()


_GOAL_AUTO_PROMPT = (
    "继续推进当前目标：先读取最新 checklist，只做尚未完成的步骤；"
    "已完成的步骤不要重复，完成后用 goal_update 附可核查证据；"
    "遇到阻塞就写明原因并停下，不要为了续跑而假装完成。"
)

_MAX_INLINE_SHELL_COMMAND = 4000


def _handle_shell(handler: HandlerBase, body: dict) -> None:
    """`!cmd` 内联 shell：用户在输入框直接敲的命令，等价于自己开终端跑。

    复用 run_shell 工具的完整执行核（workdir 限定 + check_shell 策略 +
    bwrap 隔离 + 输出上限），但不走审批 —— 命令是用户亲手输入的，
    与 PTY 终端同一信任级别；不进对话历史，避免污染模型上下文。
    """
    import threading

    from spark.tools.shell import RunShellArgs, run_shell

    state = _route_state(handler)
    command = str(body.get("command") or "").strip()
    if not command:
        handler._json(400, {"error": "command required"})
        return
    if len(command) > _MAX_INLINE_SHELL_COMMAND:
        handler._json(400, {"error": "command too long"})
        return
    try:
        timeout = int(body.get("timeout_sec") or state.cfg.agent.shell_timeout_sec)
    except (TypeError, ValueError):
        timeout = state.cfg.agent.shell_timeout_sec
    timeout = max(1, min(timeout, 3600))
    result: dict = {}

    def work() -> None:
        payload = run_shell(
            state.sandbox,
            RunShellArgs(command=command),
            timeout_sec=timeout,
            max_output_chars=state.cfg.agent.max_output_chars,
        )
        result.update(payload.model_dump())

    thread = threading.Thread(target=work, daemon=True, name="inline-shell")
    thread.start()
    thread.join(timeout=timeout + 10)
    if thread.is_alive():
        handler._json(504, {"error": "shell still running", "command": command})
        return
    if not result:
        handler._json(500, {"error": "shell produced no result"})
        return
    handler._json(
        200,
        {
            "ok": bool(result.get("ok")),
            "result": result.get("payload") or {},
        },
    )
