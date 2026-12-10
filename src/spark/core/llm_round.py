"""LLM round mixin for AgentLoop (behaviour unchanged)."""

from __future__ import annotations

import logging
import time
from collections.abc import AsyncIterator
from typing import Any

from spark.core._surface import LoopMixinSurface
from spark.core.context import build_context
from spark.core.context_budget import ContextSegment
from spark.core.reasoning import escalate, initial_effort_with_reason, is_continuation
from spark.core.tokens import estimate_message_tokens
from spark.models import ChatMessage, ToolCall, TurnEvent
from spark.providers.errors import classify_provider_error

logger = logging.getLogger(__name__)


class LLMRoundMixin(LoopMixinSurface):
    """One provider round: context, streaming, effort, guards, usage handoff."""

    _turn_effort: str | None
    _turn_effort_set: bool
    _last_model_call: dict[str, Any] | None
    _last_round: dict[str, Any]

    class _RoundBuffer:
        def __init__(self) -> None:
            self.text_parts: list[str] = []
            self.reasoning_parts: list[str] = []
            self.tool_calls: list[ToolCall] = []
            self.reported_usage: dict[str, int] | None = None
            self.error: str | None = None
            self.error_code: str | None = None
            self.error_info: dict | None = None
            self.aborted = False
            self.latency_ms = 0
            self.started_at = time.monotonic()


    def _round_preflight(self, rounds: int) -> tuple[TurnEvent | None, str | None]:
        if self.cancelled:
            return TurnEvent(type="turn_error", text="Turn cancelled"), "cancelled"
        if rounds >= self.cfg.agent.max_tool_rounds:
            issue = {
                "code": "tool_loop_limit",
                "title": "模型在工具调用里绕不出来",
                "message": (
                    f"模型连续 {rounds} 轮调用工具，仍未给出最终回答。"
                    "工具本身可能已经执行成功，但小模型没有把结果收束成答案。"
                ),
                "hint": "把任务拆成更小的一步；或换 4B 级模型。工具结果已保留在工作区，不会重复执行。",
                "retryable": True,
                "action": "settings",
                "params": {"rounds": str(rounds)},
            }
            return (
                TurnEvent(
                    type="turn_error",
                    text=str(issue["title"]),
                    data={"error": issue, **self._budget_state()},
                ),
                "max_rounds",
            )
        if self._budget_exceeded():
            budget = self._budget_state()
            cost_spent = budget.get("session_cost_usd")
            cost_limit = budget.get("session_cost_limit_usd")
            if isinstance(cost_limit, (int, float)) and isinstance(cost_spent, (int, float)):
                message = f"Cost budget exceeded ({cost_spent:.4f}/{cost_limit:.4f} USD)"
            else:
                message = (
                    "Token budget exceeded for this turn "
                    f"({self._turn_tokens}/{self.cfg.agent.max_turn_tokens})"
                )
            return TurnEvent(type="turn_error", text=message, data=budget), "budget"
        return None, None


    def _round_messages(self, memory_block: str | None) -> list[ChatMessage]:
        build = build_context(
            workdir=self.workdir,
            cfg=self.cfg,
            history=self.history,
            memory_block=memory_block,
            rehydrate_block=self._rehydrate_block(),
            tool_tokens=self._tool_overhead(),
            _compactor=self._compactor,
        )
        self._last_context = build
        messages = build.messages
        extra_tokens = 0
        if self._extra_system_prompt and messages and messages[0].role == "system":
            base_system = messages[0].content or ""
            extra = f"{base_system}\n\n{self._extra_system_prompt}"
            extra_tokens += estimate_message_tokens(ChatMessage(role="system", content=extra)) - estimate_message_tokens(
                ChatMessage(role="system", content=base_system)
            )
            messages[0] = messages[0].model_copy(update={"content": extra})
        goal_block = self._goal_block()
        if goal_block and messages and messages[0].role == "system":
            base_system = messages[0].content or ""
            extra = f"{base_system}\n\n{goal_block}"
            extra_tokens += estimate_message_tokens(ChatMessage(role="system", content=extra)) - estimate_message_tokens(
                ChatMessage(role="system", content=base_system)
            )
            messages[0] = messages[0].model_copy(update={"content": extra})
        if extra_tokens > 0:
            build.used += extra_tokens
            build.overflow = build.used > build.budget.usable
            build.segments.append(
                ContextSegment("runtime", extra_tokens, extra_tokens)
            )
        return messages


    def _effort_baseline(self) -> tuple[str, bool]:
        override = str(self._effort_override or "").strip().lower()
        if override in {"low", "medium", "high"}:
            return override, True
        return str(getattr(self.cfg.agent, "effort", "medium") or "medium"), False


    def _reasoning_effort(self) -> str | None:
        """First round: classify the prompt; later rounds: keep escalated value."""
        if not self._stream_supports_effort:
            self._effort_reason = ""
            return None
        caps = (
            getattr(self.provider, "capabilities", None)
            or self.cfg.provider.capabilities
        )
        base, fixed = self._effort_baseline()
        if not self._turn_effort_set:
            prompt = self._turn_prompt
            if not prompt:
                prompt = next(
                    (
                        str(m.content or "")
                        for m in reversed(self.history)
                        if m.role == "user" and m.content
                    ),
                    "",
                )
            if self._turn_effort and is_continuation(prompt):
                # An unfinished task keeps its depth across “继续”.
                self._turn_effort = caps.resolve_reasoning(self._turn_effort)
                self._effort_reason = "continuation" if self._turn_effort else ""
            else:
                self._turn_effort, self._effort_reason = initial_effort_with_reason(
                    prompt, base, caps, fixed=fixed
                )
            self._turn_effort_set = True
        return self._turn_effort


    def _note_reasoning_outcome(self, failed: bool) -> None:
        """Two consecutive failed tool rounds buy one level; fixed sessions don't."""
        if not self._stream_supports_effort:
            return
        _, fixed = self._effort_baseline()
        if fixed:
            return
        if not failed:
            self._reasoning_failure_streak = 0
            return
        self._reasoning_failure_streak += 1
        if self._reasoning_failure_streak < 2:
            return
        self._reasoning_failure_streak = 0
        caps = (
            getattr(self.provider, "capabilities", None)
            or self.cfg.provider.capabilities
        )
        before = self._turn_effort
        self._turn_effort = escalate(self._turn_effort, caps)
        if self._turn_effort != before:
            self._effort_reason = "failure"


    def _last_round_ttft_ms(self) -> int:
        """First-delta latency of the round that just finished, in whole ms."""
        metrics = getattr(self, "_turn_metrics", None)
        runs = getattr(metrics, "provider_runs", None) or []
        if not runs:
            return 0
        value = runs[-1].get("first_delta_ms")
        return int(value) if isinstance(value, (int, float)) else 0


    async def _stream_round(
        self, messages: list[ChatMessage], buffer: _RoundBuffer
    ) -> AsyncIterator[TurnEvent]:
        if self._turn_metrics is not None:
            self._turn_metrics.begin_provider_round(
                self._stream_extra.get("effort"), self._effort_reason
            )
        try:
            async for delta in self.provider.stream(
                messages, self._request_schemas(), **self._stream_extra
            ):
                if self.cancelled:
                    buffer.error = "cancelled"
                    buffer.aborted = True
                    yield TurnEvent(type="turn_error", text="Turn cancelled")
                    return
                if self._turn_metrics is not None:
                    self._turn_metrics.mark_delta()
                if delta.type == "reasoning" and delta.text:
                    buffer.reasoning_parts.append(delta.text)
                    # show_thinking=False 时不下发 SSE（节省带宽），仍计入 token 用量
                    if self.cfg.agent.show_thinking:
                        yield TurnEvent(type="reasoning_delta", text=delta.text)
                elif delta.type == "text" and delta.text:
                    buffer.text_parts.append(delta.text)
                    if self._turn_metrics is not None:
                        self._turn_metrics.mark_text()
                    yield TurnEvent(type="text_delta", text=delta.text)
                elif delta.type == "tool_call" and delta.tool_call:
                    buffer.tool_calls.append(delta.tool_call)
                elif delta.type == "end" and delta.usage:
                    # P1：provider 上报的真实 usage，覆盖估算口径
                    buffer.reported_usage = delta.usage
        except Exception as exc:
            # Distinguish a provider/transport failure from a logic error: the
            # former can be retried with a different model, the latter cannot.
            info = classify_provider_error(
                exc,
                self.cfg,
                stage="llm",
                live_provider=self.provider,
            )
            if info.code == "context_too_long":
                # The LLM node gets one deterministic compaction retry; do not
                # surface the first 413 as a failed turn yet.
                buffer.error = info.text
                buffer.error_code = info.code
                buffer.error_info = info.to_dict()
                if self._turn_metrics is not None:
                    self._turn_metrics.end_provider_round(error=info.text)
                return
            self._notify_safe("provider_error", info.to_dict())
            self._notify_safe(
                "turn_error",
                {"error": info.text, "stage": "llm", "diagnostic": info.to_dict()},
            )
            if self._turn_metrics is not None:
                self._turn_metrics.end_provider_round(error=info.text)
            buffer.error = info.text
            buffer.error_code = info.code
            buffer.error_info = info.to_dict()
            buffer.aborted = True
            yield TurnEvent(
                type="turn_error",
                text=info.text,
                data={"error": info.to_dict()},
            )
            return
        finally:
            buffer.latency_ms = max(
                0, int((time.monotonic() - buffer.started_at) * 1000)
            )


    def _tool_guard_events(
        self, tool_calls: list[ToolCall]
    ) -> tuple[list[TurnEvent], str | None]:
        tripped = None
        for call in tool_calls:
            guard = self._record_call(call)
            if guard is not None:
                tripped = (call.name, guard[1])
                break
        if tripped is None:
            return [], None
        name, count = tripped
        context = TurnEvent(
            type="context",
            data={
                "usage": self._context_view(),
                "circuit_breaker": {
                    "tool": name,
                    "repeats": count,
                    "limit": self.cfg.agent.max_repeat_calls,
                },
                **self._budget_state(),
            },
        )
        issue = {
            "code": "tool_repeat_loop",
            "title": "模型重复调用同一个工具",
            "message": (
                f"模型连续 {count} 次用完全相同的参数调用 {name}，"
                f"已触发保护阈值（{self.cfg.agent.max_repeat_calls}）。"
            ),
            "hint": "任务已执行到这里；换一个说法或换 4B 级模型继续。重复调用已被拦截，不会污染工作区。",
            "retryable": True,
            "action": "settings",
            "params": {"tool": name, "repeats": str(count)},
        }
        return [
            context,
            TurnEvent(
                type="turn_error",
                text=str(issue["title"]),
                data={"error": issue, **self._budget_state()},
            ),
        ], "circuit_breaker"


    async def _llm_round(self, memory_block: str | None, rounds: int):
        """一轮 LLM 调用；终值写入 ``self._last_round``。"""
        self._last_round = {"tool_calls": [], "text": "", "error": None}
        preflight_event, preflight_error = self._round_preflight(rounds)
        if preflight_event is not None:
            yield preflight_event
            if preflight_error is not None:
                self._last_round["error"] = preflight_error
            return
        if self._stream_supports_effort:
            effort = self._reasoning_effort()
            if effort:
                self._stream_extra["effort"] = effort
            else:
                self._stream_extra.pop("effort", None)
        messages: list[ChatMessage] = []
        buffer = self._RoundBuffer()
        for attempt in range(2):
            messages = self._round_messages(memory_block)
            buffer = self._RoundBuffer()
            self._reported_usage = None  # P1：本轮流式真实 usage
            async for event in self._stream_round(messages, buffer):
                yield event
            if buffer.error_code != "context_too_long" or attempt == 1:
                break
            try:
                compacted = await self._maybe_compact(force=True)
            except Exception:
                logger.debug("forced compaction failed", exc_info=True)
                compacted = None
            if not compacted:
                break
            yield TurnEvent(type="compaction", data=compacted)
        if buffer.error_code == "context_too_long":
            info = buffer.error_info or {"code": buffer.error_code, "text": buffer.error}
            self._notify_safe("provider_error", info)
            self._notify_safe(
                "turn_error",
                {"error": buffer.error, "stage": "llm", "diagnostic": info},
            )
            buffer.aborted = True
            yield TurnEvent(
                type="turn_error",
                text=buffer.error or info.get("text", "context too long"),
                data={"error": info},
            )
        # Keep both the live receipt and the durable row on the same truth:
        # the model that actually answered, not just the configured head.
        self._last_model_call: dict[str, Any] | None = {
            "profile_id": str(getattr(self.cfg, "active_profile_id", "") or ""),
            "configured_model": str(self.cfg.provider.model or ""),
            "actual_model": str(
                getattr(self.provider, "active_model", "") or self.cfg.provider.model
            ),
            "fallback_from": str(
                getattr(self.provider, "fallback_from", "") or ""
            ),
            "key_slot": int(getattr(self.provider, "last_key_slot", 0) or 0),
            "key_pool_size": sum(
                1
                for key in (getattr(self.provider, "_key_pool", []) or [])
                if key
            ),
            "latency_ms": int(getattr(buffer, "latency_ms", 0) or 0),
            "ttft_ms": self._last_round_ttft_ms(),
            "error": buffer.error or "",
            "effort": self._stream_extra.get("effort"),
            "effort_reason": self._effort_reason,
            "at": int(time.time()),
        }
        if buffer.aborted:
            self._last_round["error"] = buffer.error
            return
        if self._turn_metrics is not None:
            self._turn_metrics.end_provider_round()
        self._charge_tokens(buffer.text_parts, buffer.reasoning_parts)
        self._persist_usage(None, messages, buffer.text_parts, buffer.reasoning_parts)
        if buffer.tool_calls:
            if self._turn_metrics is not None:
                self._turn_metrics.mark_tool_call(len(buffer.tool_calls))
            guard_events, guard_error = self._tool_guard_events(buffer.tool_calls)
            for event in guard_events:
                yield event
            if guard_error is not None:
                self._last_round["error"] = guard_error
                return
        self._last_round = {
            "tool_calls": buffer.tool_calls,
            "text": "".join(buffer.text_parts),
            "error": None,
        }

