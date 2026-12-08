"""M4 推理路由：按任务难度和失败重试选择 effort。

只读 :class:`~spark.capabilities.ModelCapabilities` 的 ``reasoning_levels``，
不新增模型目录。路由输出仍交给 provider 的 ``resolve_reasoning`` 归一化，
因此能力表之外的档位不会发到端点。
"""

from __future__ import annotations

import re
from typing import Any, Literal

from spark.capabilities import ReasoningLevel

_ORDER: tuple[ReasoningLevel, ...] = ("low", "medium", "high")
_RANK: dict[str, int] = {level: rank for rank, level in enumerate(_ORDER)}

_SIMPLE = re.compile(
    r"^(?:hi|hello|hey|thanks|thank you|你好|您好|嗨|谢谢|多谢|在吗|ok|好的|"
    r"你是谁|介绍一下你自己|今天天气|现在几点|what time|who are you)\b",
    re.I,
)
_HARD = re.compile(
    r"(?:重构|实现|修复|排查|调试|迁移|设计|架构|多文件|并发|性能|死锁|"
    r"报错|异常|traceback|stack trace|test failed|pytest|build failed|"
    r"refactor|debug|implement|migrate|architect|multi[- ]file|concurren)",
    re.I,
)
_EVIDENCE = re.compile(
    r"(?:```|^\s*(?:at |File \"|Traceback|\+|-{3,})|/[\w.-]+/[\w.-]+|\b[\w.-]+\.(?:py|ts|tsx|go|rs|java|sql)\b)",
    re.I | re.M,
)
_CONTINUE_CN = re.compile(r"^(?:继续|接着|然后|下一步|修复它|改一下|继续做)")
_CONTINUE_EN = re.compile(r"^(?:do it|continue|go on|next|fix it|proceed)\b", re.I)

RouteReason = Literal[
    "",
    "fixed",
    "continuation",
    "greeting",
    "simple",
    "task",
    "complex",
    "failure",
]


def is_continuation(text: str) -> bool:
    """A short follow-up should inherit the previous turn's effort.

    Without this, a long refactor followed by “继续” would be downgraded to
    low and lose the depth that the unfinished task still needs.
    """
    stripped = (text or "").strip()
    if not stripped or len(stripped) > 40:
        return False
    return bool(_CONTINUE_CN.match(stripped) or _CONTINUE_EN.match(stripped))


def classify_with_reason(text: str) -> tuple[ReasoningLevel, RouteReason]:
    """Return the difficulty and a short reason for the UI/receipt.

    No model call and no new dependency. The result is only a starting point;
    two consecutive failed tool rounds escalate it in :func:`escalate`.
    """
    stripped = (text or "").strip()
    if not stripped:
        return "medium", "task"
    if len(stripped) <= 40 and _SIMPLE.search(stripped):
        return "low", "greeting"
    hard_hits = len({hit.lower() for hit in _HARD.findall(stripped)})
    evidence = bool(_EVIDENCE.search(stripped))
    long_task = len(stripped) > 800 or stripped.count("\n") > 12
    if hard_hits + int(evidence) + int(long_task) >= 2:
        return "high", "complex"
    if not hard_hits and not evidence and len(stripped) <= 120 and stripped.count("\n") <= 2:
        return "low", "simple"
    return "medium", "task"


def classify(text: str) -> ReasoningLevel:
    return classify_with_reason(text)[0]


def _levels(caps: Any) -> list[str]:
    levels = list(getattr(caps, "reasoning_levels", []) or [])
    return [level for level in levels if level in _RANK]


def initial_effort_with_reason(
    text: str,
    base: str,
    caps: Any,
    *,
    fixed: bool = False,
) -> tuple[str | None, RouteReason]:
    """Pick the first-round effort and explain where it came from."""
    levels = _levels(caps)
    if not levels:
        return None, ""
    base = base if base in levels else str(getattr(caps, "default_reasoning", levels[0]))
    if fixed:
        return base, "fixed"
    difficulty, reason = classify_with_reason(text)
    rank = _RANK.get(base, 1)
    if difficulty == "low" and rank > 0:
        rank -= 1
    elif difficulty == "high" and rank < 2:
        rank += 1
    target = _ORDER[rank]
    if target in levels:
        return target, reason
    # Only odd capability tables (e.g. high+low without medium) reach this.
    above = [level for level in levels if _RANK[level] > _RANK[target]]
    if above:
        return min(above, key=lambda level: _RANK[level]), reason
    below = [level for level in levels if _RANK[level] <= _RANK[target]]
    return (max(below, key=lambda level: _RANK[level]) if below else levels[0]), reason


def initial_effort(
    text: str,
    base: str,
    caps: Any,
    *,
    fixed: bool = False,
) -> str | None:
    """Backward-compatible effort-only wrapper."""
    return initial_effort_with_reason(text, base, caps, fixed=fixed)[0]


def escalate(effort: str | None, caps: Any) -> str | None:
    """Raise one advertised level after a failed tool round; cap at the top."""
    levels = _levels(caps)
    if not levels:
        return None
    if effort not in levels:
        return levels[0]
    higher = [level for level in levels if _RANK[level] > _RANK[effort]]
    return min(higher, key=lambda level: _RANK[level]) if higher else effort


__all__ = [
    "RouteReason",
    "classify",
    "classify_with_reason",
    "escalate",
    "initial_effort",
    "initial_effort_with_reason",
    "is_continuation",
]
