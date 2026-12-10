"""Token accounting and budget mixin for AgentLoop (behaviour unchanged)."""

from __future__ import annotations

import logging

from spark.core._surface import LoopMixinSurface
from spark.core.tokens import estimate_message_tokens
from spark.models import ChatMessage

logger = logging.getLogger(__name__)


class UsageMixin(LoopMixinSurface):
    """Per-turn token charge, durable usage rows, and budget checks."""

    def _charge_tokens(self, text_parts: list[str], reasoning_parts: list[str]) -> int:
        added = estimate_message_tokens(
            ChatMessage(role="assistant", content="".join(text_parts) or None)
        ) + estimate_message_tokens(
            ChatMessage(role="assistant", content="".join(reasoning_parts) or None)
        )
        self._turn_tokens += added
        return added


    def _persist_usage(
        self,
        message_id: int | None,
        messages: list[ChatMessage],
        text_parts: list[str],
        reasoning_parts: list[str],
    ) -> None:
        """Write per-turn token spend into the SQLite audit table.

        P1：优先使用 provider 流式上报的真实 usage（``source="reported"``，
        来自 ChatDelta(type="end", usage=...)）；未上报时回退启发式估算
        （``source="estimated"``）。
        """
        try:
            input_est = sum(estimate_message_tokens(m) for m in messages)
            output_est = estimate_message_tokens(
                ChatMessage(role="assistant", content="".join(text_parts) or None)
            )
            reasoning_est = estimate_message_tokens(
                ChatMessage(role="assistant", content="".join(reasoning_parts) or None)
            )
            source = "estimated"
            cache_read = 0
            cache_write = 0
            ru = getattr(self, "_reported_usage", None)
            if ru:
                in_tok = int(ru.get("prompt_tokens") or 0)
                out_tok = int(ru.get("completion_tokens") or 0)
                reasoning_tok = int(ru.get("reasoning_tokens") or 0)
                cache_read = int(ru.get("cache_read_tokens") or 0)
                cache_write = int(ru.get("cache_write_tokens") or 0)
                if in_tok or out_tok or reasoning_tok:
                    input_est, output_est, reasoning_est = in_tok, out_tok, reasoning_tok
                    source = "reported"
            self.store.append_token_usage(
                self.session_id,
                message_id,
                input_est,
                output_est,
                reasoning_est,
                source=source,
                model=(
                    str(getattr(self.provider, "active_model", "") or "")
                    or self.cfg.provider.model
                ),
                provider=str(self.cfg.provider.name),
                cache_read_tokens=cache_read,
                cache_write_tokens=cache_write,
                profile_id=str(getattr(self.cfg, "active_profile_id", "") or ""),
                fallback_from=str(
                    getattr(self.provider, "fallback_from", "") or ""
                ),
                latency_ms=int(
                    (getattr(self, "_last_model_call", None) or {}).get("latency_ms", 0)
                    or 0
                ),
                ttft_ms=int(
                    (getattr(self, "_last_model_call", None) or {}).get("ttft_ms", 0)
                    or 0
                ),
                effort=str(self._stream_extra.get("effort") or ""),
                effort_reason=self._effort_reason,
            )
            # P2 replay：turn 级聚合（replay flush 用，失败不影响主流程）
            totals = getattr(self, "_turn_usage_totals", None)
            if totals is not None:
                try:
                    totals["input_tokens"] = int(totals.get("input_tokens", 0)) + int(input_est)
                    totals["output_tokens"] = int(totals.get("output_tokens", 0)) + int(output_est)
                    totals["reasoning_tokens"] = int(totals.get("reasoning_tokens", 0)) + int(reasoning_est)
                    totals["cache_read_tokens"] = int(totals.get("cache_read_tokens", 0)) + cache_read
                    totals["cache_write_tokens"] = int(totals.get("cache_write_tokens", 0)) + cache_write
                    if source == "reported":
                        totals["source"] = "reported"
                    call_cost = self.store._estimate_cost(
                        self.cfg.provider.model,
                        {
                            "input_tokens": input_est,
                            "output_tokens": output_est,
                            "cache_read_tokens": cache_read,
                            "cache_write_tokens": cache_write,
                        },
                    )
                    if call_cost is not None:
                        totals["cost_usd"] = round(
                            float(totals.get("cost_usd", 0.0)) + call_cost, 6
                        )
                except (TypeError, ValueError):
                    pass
        except Exception:
            logger.debug("persist token usage failed", exc_info=True)


    def _budget_exceeded(self) -> bool:
        limit = getattr(self.cfg.agent, "max_turn_tokens", 0) or 0
        if limit > 0 and self._turn_tokens >= limit:
            return True
        cost_limit = float(getattr(self.cfg.agent, "max_session_cost_usd", 0) or 0)
        if cost_limit > 0:
            try:
                cost = self.store.session_token_usage(
                    self.session_id, model=self.cfg.provider.model
                ).get("cost_usd")
            except Exception:
                cost = None
            if isinstance(cost, (int, float)) and cost >= cost_limit:
                return True
        return False


    def _budget_state(self) -> dict:
        limit = getattr(self.cfg.agent, "max_turn_tokens", 0) or 0
        session_cost = None
        cost_limit = float(getattr(self.cfg.agent, "max_session_cost_usd", 0) or 0)
        if cost_limit > 0:
            try:
                session_cost = self.store.session_token_usage(
                    self.session_id, model=self.cfg.provider.model
                ).get("cost_usd")
            except Exception:
                session_cost = None
        return {
            "turn_tokens": self._turn_tokens,
            "turn_token_limit": limit or None,
            "session_cost_usd": session_cost,
            "session_cost_limit_usd": cost_limit or None,
        }

