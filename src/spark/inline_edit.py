"""Inline edit / next-edit-suggestion engine (Phase 3).

This is deliberately *not* full Tab completion. It handles two editor-native
actions with an explicit user intent:

- ``edit``: the selected code plus a natural-language instruction -> a
  replacement for that selection;
- ``nes``: the text around the caret -> a small next edit suggestion.

The model is asked to return code only. Spark still treats the output as untrusted:
the extension shows it as an inline diff and only applies it after an explicit
accept, so a hallucinated block cannot silently overwrite a file.
"""

from __future__ import annotations

import asyncio
import re
import time
from typing import Any

MAX_SELECTION_CHARS = 12_000
MAX_CONTEXT_CHARS = 6_000
MAX_OUTPUT_CHARS = 20_000

_SYSTEM = """You are Spark's inline code editor. You return only the code that should replace the selection or be inserted at the caret.
Rules:
- Output code only. No Markdown fences, no prose, no explanations.
- Preserve the file's language, indentation and naming conventions.
- For an edit request, return the complete replacement for the selected text, not a fragment.
- For a next-edit request, return the smallest useful insertion or replacement; if no edit is warranted, output nothing.
- Never invent imports or APIs that are not present or clearly required.
- If the instruction asks for a change, never return the selected text unchanged.
"""

_FENCE = re.compile(r"```[a-zA-Z0-9_+.-]*\s*\n(.*?)\n```", re.S)
# Models sometimes echo the prompt's XML-ish delimiters. They are never part
# of the replacement and would be written into the file if left in.
_ECHOED_TAG = re.compile(
    r"</?(?:selection|prefix|suffix|before_selection|after_selection)>",
    re.I,
)
# A reasoning model may put its analysis in `content` (not reasoning_content)
# and then append the code. Start after the analysis block when we can see the
# marker, rather than writing "Thinking Process: ..." into the user's file.
_PROSE_MARKER = re.compile(
    r"^\s*(?:thinking process|analysis|reasoning|思考过程|分析过程|分析)\s*[:：]?\s*$",
    re.I,
)
_CODE_SHAPE = (
    r"(?:"
    r"(?:def|function|fn|func)\s+\w+\s*\("
    r"|class\s+\w+"
    r"|(?:const|let|var)\s+\w+\s*="
    r"|(?:public|private|protected)\s+"
    r"|#include\s*[<\"]"
    r"|package\s+\w+"
    r"|using\s+\w+"
    r"|impl\s+\w+"
    r"|<\?php"
    r")"
)
_CODE_START = re.compile(r"^\s*(?:" + _CODE_SHAPE + r"|import |from |return |if |for |while |[{}])")
# Prose and code sometimes share a line: "Simple fix: ... .def add(...)".
# Require a code shape (name/paren/assignment), not just the word "function"
# in an English sentence like "function to do addition".
_CODE_INLINE = re.compile(r"(?<![\w])" + _CODE_SHAPE)
_SENTENCE_END = re.compile(r"[.!?。！？:：]")
_PROSE_HINT = re.compile(
    r"\b(?:we|the user|replacement|output|need|preserve|instruction)\b|需要|替换|输出|保持",
    re.I,
)


def _strip_reasoning_prose(text: str) -> str:
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if not _PROSE_MARKER.match(line):
            continue
        for start in range(index + 1, len(lines)):
            candidate = lines[start]
            if not candidate.strip() or _PROSE_MARKER.match(candidate):
                continue
            if _CODE_START.match(candidate) or candidate.startswith(("    ", "\t")):
                return "\n".join(lines[start:]).strip()
        break
    return text


def _drop_leading_prose(text: str) -> str:
    matches = list(_CODE_START.finditer(text)) + list(_CODE_INLINE.finditer(text))
    if not matches:
        # The model may glue prose to code: "...to a+bdef add(...)".
        glued = re.search(r"(?:def|function|fn|func|class)\s+\w+\s*\(", text)
        if glued and glued.start() > 0:
            return text[glued.start() :].lstrip()
        return text
    matches.sort(key=lambda m: m.start())
    start = matches[0].start()
    # A model may emit code, then a prose aside, then the actual replacement.
    # When a prose hint sits between two code starts, keep the last one.
    if len(matches) > 1:
        last = matches[-1].start()
        between = text[start:last]
        if _PROSE_HINT.search(between):
            return text[last:].lstrip()
    prefix = text[:start]
    if start:
        stripped = prefix.strip()
        prose_like = (
            _SENTENCE_END.search(prefix)
            or prefix.rstrip().endswith("```")
            or (
                len(stripped.split()) >= 4
                and not stripped.startswith(("@", "#", "//", "/*", "*"))
                and not any(ch in stripped for ch in "=(){}[];")
            )
        )
        if prose_like:
            return text[start:].lstrip()
    return text


def _clean(text: str) -> str:
    text = (text or "").strip()
    text = _ECHOED_TAG.sub("", text).strip()
    m = _FENCE.search(text)
    if m:
        text = m.group(1).strip()
    # A fenced block can still contain a prose preamble; clean it the same way.
    text = _strip_reasoning_prose(text)
    text = _drop_leading_prose(text)
    text = _ECHOED_TAG.sub("", text).strip()
    return text[:MAX_OUTPUT_CHARS]


def _clip(text: str, limit: int) -> str:
    text = text or ""
    return text if len(text) <= limit else text[:limit] + "\n... [truncated]"


def _messages(request: dict) -> list[Any]:
    from spark.models import ChatMessage

    mode = str(request.get("mode") or "edit")
    language = str(request.get("language") or "")
    path = str(request.get("path") or "")
    selected = _clip(str(request.get("selected") or ""), MAX_SELECTION_CHARS)
    prefix = _clip(str(request.get("prefix") or ""), MAX_CONTEXT_CHARS)
    suffix = _clip(str(request.get("suffix") or ""), MAX_CONTEXT_CHARS)
    instruction = str(request.get("instruction") or "").strip()
    if mode == "nes":
        prompt = (
            f"File: {path}\nLanguage: {language}\n\n"
            "Text before the caret:\n<prefix>\n"
            f"{prefix}\n</prefix>\n\nText after the caret:\n<suffix>\n{suffix}\n</suffix>\n\n"
            "Suggest the next edit. Output only the code to insert at the caret."
        )
    else:
        context = ""
        if prefix or suffix:
            context = (
                "\n\nSurrounding file context (do not repeat it in the output):"
                "\n<before_selection>\n"
                f"{prefix}\n</before_selection>\n"
                "<after_selection>\n"
                f"{suffix}\n</after_selection>\n"
            )
        prompt = (
            f"File: {path}\nLanguage: {language}\nInstruction: {instruction}\n"
            f"{context}\n"
            "Selected text:\n<selection>\n"
            f"{selected}\n</selection>\n\n"
            "Return the complete replacement for the selection."
        )
    return [
        ChatMessage(role="system", content=_SYSTEM),
        ChatMessage(role="user", content=prompt),
    ]


async def generate_inline_edit(provider: Any, request: dict, timeout_sec: float = 12.0) -> dict:
    """Run one bounded model call; raise only for provider/transport failures."""
    started = time.monotonic()
    mode = "nes" if str(request.get("mode") or "") == "nes" else "edit"
    messages = _messages({**request, "mode": mode})
    # Inline edits are short by contract. A low ceiling keeps a reasoning
    # model from spending ten seconds on hidden tokens before the code.
    if hasattr(provider, "max_output_tokens"):
        selected_chars = len(str(request.get("selected") or ""))
        provider.max_output_tokens = min(2000, max(600, selected_chars // 3 + 200))
    chunks: list[str] = []
    usage = None

    async def _collect() -> None:
        nonlocal usage
        async for delta in provider.stream(messages, [], effort=None):
            if getattr(delta, "text", None):
                chunks.append(str(delta.text))
            if getattr(delta, "usage", None):
                usage = delta.usage
            if sum(len(x) for x in chunks) > MAX_OUTPUT_CHARS * 2:
                break

    try:
        await asyncio.wait_for(_collect(), timeout=timeout_sec)
    except asyncio.TimeoutError:
        return {
            "ok": False,
            "mode": mode,
            "text": "",
            "unchanged": False,
            "error": f"inline edit timed out after {timeout_sec:g}s",
            "latency_ms": round((time.monotonic() - started) * 1000, 1),
            "usage": {},
        }
    text = _clean("".join(chunks))
    selected = str(request.get("selected") or "").strip()
    unchanged = mode == "edit" and bool(selected) and text.strip() == selected
    latency_ms = round((time.monotonic() - started) * 1000, 1)
    return {
        "ok": (bool(text) and not unchanged) or mode == "nes",
        "mode": mode,
        "text": text,
        "unchanged": unchanged,
        "error": "model returned the selection unchanged" if unchanged else "",
        "latency_ms": latency_ms,
        "usage": usage or {},
    }


async def generate_inline_edit_resilient(
    provider: Any,
    request: dict,
    timeout_sec: float = 7.0,
    attempts: int = 2,
) -> dict:
    """Retry a timed-out/empty inline call once with a fresh bounded attempt.

    The production tail showed ~3% hard timeouts at 12s. Waiting the full 12s
    and then retrying would double the user-visible worst case, so the first
    attempt gets a shorter budget; a timeout or empty body is retried once.
    Unchanged output is a valid model decision, not a transport failure, and is
    returned immediately.
    """
    started = time.monotonic()
    last: dict = {}
    for attempt in range(max(1, attempts)):
        try:
            result = await generate_inline_edit(provider, request, timeout_sec=timeout_sec)
        except Exception as exc:  # noqa: BLE001 — provider failures are retryable here
            last = {
                "ok": False,
                "mode": "nes" if str(request.get("mode") or "") == "nes" else "edit",
                "text": "",
                "unchanged": False,
                "error": str(exc)[:300],
                "latency_ms": 0,
                "usage": {},
            }
            continue
        result["attempts"] = attempt + 1
        result["attempt_latency_ms"] = result.get("latency_ms", 0)
        result["latency_ms"] = round((time.monotonic() - started) * 1000, 1)
        if result.get("ok") or result.get("unchanged") or str(result.get("text") or "").strip():
            return result
        last = result
    last["attempts"] = max(1, attempts)
    last["latency_ms"] = round((time.monotonic() - started) * 1000, 1)
    last["error"] = str(last.get("error") or "inline edit returned no code")
    return last
