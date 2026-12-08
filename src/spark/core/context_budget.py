"""Context budget contract: one deterministic ledger for every model request.

Inspired by three production patterns:
* Codex: usable window = window * effective_context_window_percent; auto-compact
  below the hard cap; tool output has its own token limit.
* OpenCode: reserve a buffer for output, keep a recent tail, compact near the
  usable limit instead of waiting for a provider 413.
* Claude Code: show a per-segment breakdown (system / project / tools / history)
  and preserve the live turn while trimming older work.

The contract is deliberately small: budget math, a measured segment list, and
text shrinking. Message selection lives in ``core.context`` because it needs the
project instruction loader and the system prompt.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from spark.capabilities import effective_context_limit
from spark.core.tokens import estimate_tokens

#: Default output head-room (Codex keeps ~5%, OpenCode 15% of large windows).
#: Spark caps it at 8k so a 32k model still has ~29k for input.
_MAX_OUTPUT_RESERVE = 8192
_MIN_OUTPUT_RESERVE = 512

#: Tool schemas may use at most this share of the usable window. Above it the
#: registry exposes a smaller coding-first surface, so history/summary/current
#: turn are never starved by 81 built-in schemas on an 8k model.
_TOOL_BUDGET_SHARE = 0.55


@dataclass(frozen=True)
class ContextBudget:
    window: int
    usable: int
    output_reserve: int
    tool_tokens: int
    compact_at: int

    @classmethod
    def from_cfg(cls, cfg: Any, tool_tokens: int = 0) -> "ContextBudget":
        window = max(1, int(effective_context_limit(cfg)))
        reserve = (
            0
            if window < 2048
            else min(_MAX_OUTPUT_RESERVE, max(_MIN_OUTPUT_RESERVE, int(window * 0.1)))
        )
        usable = max(1, window - reserve)
        threshold = float(getattr(getattr(cfg, "context", None), "compact_threshold", 0.85))
        threshold = min(0.99, max(0.1, threshold))
        return cls(
            window=window,
            usable=usable,
            output_reserve=reserve,
            tool_tokens=max(0, tool_tokens),
            compact_at=max(1, int(usable * threshold)),
        )

    @property
    def input_limit(self) -> int:
        """Tokens available to non-tool messages (system, memory, history)."""
        return max(0, self.usable - self.tool_tokens)

    @property
    def tool_budget(self) -> int:
        """Upper bound for tool schemas on this window."""
        return max(0, int(self.usable * _TOOL_BUDGET_SHARE))

    def as_dict(self) -> dict[str, int]:
        return {
            "window": self.window,
            "usable": self.usable,
            "output_reserve": self.output_reserve,
            "tool_tokens": self.tool_tokens,
            "compact_at": self.compact_at,
            "input_limit": self.input_limit,
        }


@dataclass
class ContextSegment:
    kind: str
    tokens: int
    limit: int = 0
    dropped: int = 0
    truncated: int = 0

    def as_dict(self) -> dict[str, int | str]:
        return {
            "kind": self.kind,
            "tokens": self.tokens,
            "limit": self.limit,
            "dropped": self.dropped,
            "truncated": self.truncated,
        }


@dataclass
class ContextBuild:
    messages: list[Any]
    budget: ContextBudget
    segments: list[ContextSegment] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)
    used: int = 0
    overflow: bool = False

    def usage(self) -> dict[str, Any]:
        return {
            "used": self.used,
            "limit": self.budget.window,
            "percent": round(self.used * 100 / max(1, self.budget.window), 1),
            **self.budget.as_dict(),
            "segments": [s.as_dict() for s in self.segments if s.tokens],
            "dropped": list(self.dropped),
            "overflow": self.overflow,
        }

    def as_dict(self) -> dict[str, Any]:
        return {
            **self.usage(),
            "message_count": len(self.messages),
        }


def shrink_text(
    text: str, max_tokens: int, *, marker: str = "\n…[context clipped]…\n"
) -> str:
    """Head/tail shrink a text block to a token budget.

    ``estimate_tokens`` uses the local heuristic unless a model tokenizer is
    explicitly supplied; binary search keeps this deterministic and cheap.
    """
    value = str(text or "")
    if not value or max_tokens <= 0:
        return "" if value else value
    if estimate_tokens(value) <= max_tokens:
        return value
    marker = str(marker)
    budget = max_tokens - estimate_tokens(marker)
    if budget <= 0:
        return ""
    low, high = 0, len(value)
    while low < high:
        mid = (low + high + 1) // 2
        head = max(1, mid * 4 // 5)
        tail = mid - head
        sample = value[:head] + marker + (value[-tail:] if tail else "")
        if estimate_tokens(sample) <= max_tokens:
            low = mid
        else:
            high = mid - 1
    if low <= 0:
        return ""
    head = max(1, low * 4 // 5)
    tail = low - head
    return value[:head] + marker + (value[-tail:] if tail else "")


__all__ = ["ContextBudget", "ContextBuild", "ContextSegment", "shrink_text"]
