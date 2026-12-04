"""Shared helpers for sqlite mixins."""

from __future__ import annotations


def _history_snippet(content: str, tokens: set[str], *, radius: int = 180) -> str:
    """A compact recall snippet around the first matching token."""
    low = content.lower()
    pos = -1
    for token in sorted(tokens, key=len, reverse=True):
        pos = low.find(token.lower())
        if pos >= 0:
            break
    if pos < 0:
        pos = 0
    start = max(0, pos - radius)
    end = min(len(content), pos + radius * 2)
    snippet = " ".join(content[start:end].split())
    if start > 0:
        snippet = "…" + snippet
    if end < len(content):
        snippet += "…"
    return snippet
