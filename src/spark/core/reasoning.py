"""M4 推理路由：按任务难度和失败重试选择 effort。

只读 :class:`~spark.capabilities.ModelCapabilities` 的 ``reasoning_levels``，
不新增模型目录。路由输出仍交给 provider 的 ``resolve_reasoning`` 归一化，
因此能力表之外的档位不会发到端点。
"""

from __future__ import annotations

import re
from typing import Any, Literal

ReasoningLevel = Literal["low", "medium", "high"]
_RANK = {"low": 0, "medium": 1, "high": 2}
_BASE = ("low", "medium", "high")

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


def classify(text: str) -> ReasoningLevel:
    """Cheap heuristic: greeting/one-liner low, code-heavy or failure high.

    No model call and no new dependency. The result is only a starting point;
    a failed tool round escalates it in :func:`escalate`.
    """
    stripped = (text or "").strip()
    if not stripped:
        return "medium"
    if len(stripped) <= 40 and _SIMPLE.search(stripped):
        return "low"
    hard_hits = len({hit.lower() for hit in _HARD.findall(stripped)})
    evidence = bool(_EVIDENCE.search(stripped))
    long_task = len(stripped) > 800 or stripped.count("\n") > 12
    if hard_hits + int(evidence) + int(long_task) >= 2:
        return "high"
    if not hard_hits and not evidence and len(stripped) <= 120 and stripped.count("\n") <= 2:
        return "low"
    return "medium"


def _levels(caps: Any) -> list[str]:
    levels = list(getattr(caps, "reasoning_levels", []) or [])
    return [level for level in levels if level in _RANK]


def initial_effort(
    text: str,
    base: str,
    caps: Any,
    *,
    fixed: bool = False,
) -> str | None:
    """Pick the first-round effort from the task text.

    ``fixed=True`` means a session explicitly chose low/medium/high; task
    difficulty and later failures must not override it. ``base`` is the
    configured or session baseline, and is returned clamped to the model's
    advertised levels.
    """
    levels = _levels(caps)
    if not levels:
        return None
    base = base if base in levels else str(getattr(caps, "default_reasoning", levels[0]))
    if fixed:
        return base
    difficulty = classify(text)
    rank = _RANK.get(base, 1)
    if difficulty == "low" and rank > 0:
        rank -= 1
    elif difficulty == "high" and rank < 2:
        rank += 1
    target = _BASE[rank]
    if target in levels:
        return target
    # Only odd capability tables (e.g. high+low without medium) reach this.
    above = [level for level in levels if _RANK[level] > _RANK[target]]
    if above:
        return min(above, key=_RANK.get)
    below = [level for level in levels if _RANK[level] <= _RANK[target]]
    return max(below, key=_RANK.get) if below else levels[0]


def escalate(effort: str | None, caps: Any) -> str | None:
    """Raise one advertised level after a failed tool round; cap at the top."""
    levels = _levels(caps)
    if not levels:
        return None
    if effort not in levels:
        return levels[0]
    higher = [level for level in levels if _RANK[level] > _RANK[effort]]
    return min(higher, key=_RANK.get) if higher else effort


__all__ = ["ReasoningLevel", "classify", "escalate", "initial_effort"]
