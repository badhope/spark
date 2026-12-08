from __future__ import annotations

import asyncio
import logging
import time
from pathlib import Path
from stat import S_ISREG
from typing import Any

from spark.capabilities import effective_context_limit
from spark.core.context import (
    load_agents_md,
    system_prompt,
)
from spark.core.context_budget import ContextBudget
from spark.core.tokens import estimate_message_tokens, estimate_tool_overhead
from spark.models import ChatMessage
from spark.sandbox import safe_bare_filename

logger = logging.getLogger(__name__)

# Rehydrate the working set after a compaction: the summary keeps the
# narrative, these filenames keep the coordinates. Bounded so a 32k window
# never loses all old history to a handful of large files.
_REHYDRATE_TOOLS = {
    "read_file": "read",
    "write_file": "modified",
    "apply_patch": "modified",
    "apply_edit": "modified",
    "notebook_edit": "modified",
}
_REHYDRATE_TTL_SECONDS = 1800
_REHYDRATE_MAX_FILES = 5
_REHYDRATE_MAX_CHARS = 24_000
_REHYDRATE_FILE_CHARS = 6_000
_REHYDRATE_MAX_BYTES = 8 * 1024 * 1024
_REHYDRATE_SKIP_SUFFIXES = {
    ".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz",
    ".tgz", ".rar", ".7z", ".mp3", ".mp4", ".wav", ".woff", ".woff2", ".ttf",
    ".pyc", ".so", ".dylib", ".dll", ".exe", ".bin", ".sqlite", ".db",
}


class ContextWindowMixin:
    @staticmethod
    def _calculate_history_tokens(history: list[ChatMessage]) -> int:
        return sum(
            estimate_message_tokens(message)
            for message in history
            if message.role != "system"
        )

    def _set_history_cache(self: Any) -> None:
        self._history_source = self.history
        self._history_tokens = self._calculate_history_tokens(self.history)
        self._history_length = len(self.history)
        self._history_tail = self.history[-1] if self.history else None

    def _sync_history_tokens(self: Any) -> None:
        tail = self.history[-1] if self.history else None
        if (
            self.history is self._history_source
            and len(self.history) == self._history_length
            and tail is self._history_tail
        ):
            return
        self._set_history_cache()

    def _replace_history(self: Any, history: list[ChatMessage]) -> None:
        self.history = history
        self._set_history_cache()

    def _append_history(self: Any, message: ChatMessage) -> None:
        self._sync_history_tokens()
        self.history.append(message)
        if message.role != "system":
            self._history_tokens += estimate_message_tokens(message)
        self._history_length = len(self.history)
        self._history_tail = message

    def _system_prompt_file_key(self: Any) -> tuple | None:
        try:
            stat_result = self._system_prompt_resource.stat()  # type: ignore[attr-defined]
        except (OSError, NotImplementedError):
            return None
        return (
            "ok",
            stat_result.st_mtime_ns,
            stat_result.st_size,
            getattr(stat_result, "st_ino", 0),
        )

    def _agents_file_key(self: Any) -> tuple:
        name = self.cfg.context.agents_md
        base = self.workdir.resolve()
        prefix = (name, self.cfg.context.max_fragment_chars, str(base))
        if not name or not safe_bare_filename(name):
            return prefix + ("invalid",)
        try:
            resolved = (base / name).resolve()
            stat_result = resolved.stat()
        except OSError as exc:
            return prefix + ("error", type(exc).__name__)
        if not resolved.is_relative_to(base) or not S_ISREG(stat_result.st_mode):
            return prefix + ("not_file", str(resolved))
        return prefix + (
            "ok",
            str(resolved),
            stat_result.st_mtime_ns,
            stat_result.st_size,
            getattr(stat_result, "st_ino", 0),
        )

    def _prompt_tokens(self: Any) -> int:
        """Token estimate for the prompt side (system + agents.md + memory slot).

        Uses :func:`spark.core.context.system_prompt` — the exact prompt
        ``build_messages`` sends — so the usage meter can never drift from
        what is actually charged (environment block, mode hint and skills
        injection included).
        """
        system_key = self._system_prompt_file_key()
        if system_key is None or system_key != self._system_prompt_cache_key:
            self._system_prompt_tokens = estimate_message_tokens(
                ChatMessage(
                    role="system", content=system_prompt(self.workdir, self.cfg)
                )
            )
            self._system_prompt_cache_key: tuple[Any, Any] | None = system_key
        agents_key = self._agents_file_key()
        if agents_key != self._agents_cache_key:
            agents = load_agents_md(self.workdir, self.cfg)
            self._agents_tokens = (
                estimate_message_tokens(ChatMessage(role="user", content=agents))
                if agents
                else 0
            )
            self._agents_cache_key = agents_key
        return self._system_prompt_tokens + self._agents_tokens + 512

    def _usage(self: Any) -> dict:
        """Legacy three-field usage (kept stable for tight perf/contract tests)."""
        self._sync_history_tokens()
        limit = effective_context_limit(self.cfg)
        total = self._prompt_tokens() + self._history_tokens + self._tool_overhead()
        return {
            "used": total,
            "limit": limit,
            "percent": round(total * 100 / max(1, limit), 1),
        }

    def _context_view(self: Any) -> dict:
        """Status payload: usage plus the same budget ledger the builder uses."""
        usage = self._usage()
        budget = ContextBudget.from_cfg(self.cfg, self._tool_overhead())
        last = getattr(self, "_last_context", None)
        limits = {s.kind: s.limit for s in last.segments} if last else {}
        # Split the cached history total into summary / older history / current
        # turn without re-tokenizing: the current turn starts at the last user.
        current_start = max(
            (i for i, m in enumerate(self.history) if m.role == "user"), default=-1
        )
        summary_tokens = 0
        current_tokens = 0
        older_tokens = 0
        for i, message in enumerate(self.history):
            tokens = estimate_message_tokens(message)
            if message.role == "summary":
                summary_tokens += tokens
            elif current_start >= 0 and i >= current_start:
                current_tokens += tokens
            elif message.role != "system":
                older_tokens += tokens
        rehydrate = self._rehydrate_block()
        rehydrate_tokens = 0
        if rehydrate:
            rehydrate_tokens = int(getattr(self, "_post_compact_tokens", 0))
            if not rehydrate_tokens:
                rehydrate_tokens = estimate_message_tokens(
                    ChatMessage(role="user", content=rehydrate)
                )
        # The meter must show the block that will actually be sent next round.
        used_with_rehydrate = usage["used"] + rehydrate_tokens
        usage = {
            **usage,
            "used": used_with_rehydrate,
            "percent": round(used_with_rehydrate * 100 / max(1, usage["limit"]), 1),
        }
        segments = [
            {
                "kind": "system",
                "tokens": self._system_prompt_tokens,
                "limit": limits.get("system", 0),
            },
            {
                "kind": "project",
                "tokens": self._agents_tokens,
                "limit": limits.get("project", 0),
            },
            {"kind": "memory", "tokens": 512, "limit": limits.get("memory", 0)},
            {
                "kind": "summary",
                "tokens": summary_tokens,
                "limit": limits.get("summary", 0),
            },
            {
                "kind": "rehydrate",
                "tokens": rehydrate_tokens,
                "limit": limits.get("rehydrate", 0),
            },
            {
                "kind": "history",
                "tokens": older_tokens,
                "limit": limits.get("history", 0),
            },
            {
                "kind": "current",
                "tokens": current_tokens,
                "limit": limits.get("current", budget.input_limit),
            },
            {"kind": "tools", "tokens": budget.tool_tokens, "limit": budget.tool_tokens},
        ]
        return {
            **usage,
            **budget.as_dict(),
            "segments": segments,
            "tool_count": len(self._request_schemas()),
            "tool_total": len(self.registry.schemas()),
            "dropped": list(last.dropped) if last else [],
            "overflow": usage["used"] > budget.usable,
        }

    def _request_tool_budget(self: Any) -> int:
        """Max tokens the model-facing tool schema may consume this request."""
        return ContextBudget.from_cfg(self.cfg).tool_budget

    def _request_schemas(self: Any, max_tokens: int | None = None) -> list[dict[str, Any]]:
        """Return the budget-filtered tool surface used for request + validation.

        The registry keeps every handler; only the schemas shown to the model
        shrink. A normal 32k+ window is unchanged because all schemas fit.
        """
        budget = self._request_tool_budget() if max_tokens is None else max_tokens
        filtered = getattr(self.registry, "schemas_for_budget", None)
        if callable(filtered):
            return filtered(budget)
        return self.registry.schemas()

    def _tool_overhead(self: Any) -> int:
        budget = self._request_tool_budget()
        key = (self.registry.schema_revision, budget)
        if key != self._tool_schema_cache_key:
            self._tool_overhead_tokens = estimate_tool_overhead(
                self._request_schemas(budget)
            )
            self._tool_schema_cache_key: tuple[int, int] | None = key
        return self._tool_overhead_tokens

    def _get_compactor(self: Any):
        """Construct the compactor on first use (see __init__)."""
        if self._compactor is None:
            from spark.core.compact import Compactor

            self._compactor = Compactor(provider=self.provider, cfg=self.cfg, workdir=self.workdir)
        return self._compactor

    def _record_touched_file(self: Any, call: Any, ok: bool) -> None:
        """Remember the last files a successful read/write touched.

        Called from ``_persist_tool`` (one line, no extra I/O). The actual
        excerpt is read once, after a compaction, not on every tool call.
        """
        action = _REHYDRATE_TOOLS.get(str(getattr(call, "name", "")))
        if action is None or not ok:
            return
        args = getattr(call, "arguments", None)
        if not isinstance(args, dict):
            return
        raw = args.get("path") or args.get("file_path") or args.get("notebook_path")
        if not isinstance(raw, str) or not raw.strip():
            return
        try:
            resolved = self.registry.ctx.sandbox.resolve(raw)
        except Exception:  # path escaped / protected / malformed: never fail a turn
            return
        if not resolved.is_file():
            return
        recent = getattr(self, "_recent_files", None)
        if recent is None:
            recent = {}
            self._recent_files = recent
        key = str(resolved)
        recent.pop(key, None)
        recent[key] = {"path": key, "action": action, "ts": time.monotonic()}
        while len(recent) > 12:
            recent.pop(next(iter(recent)))

    def _snapshot_recent_files(self: Any) -> list[dict[str, Any]]:
        recent = getattr(self, "_recent_files", {}) or {}
        now = time.monotonic()
        live = [
            item
            for item in recent.values()
            if now - float(item.get("ts", 0)) <= _REHYDRATE_TTL_SECONDS
        ]
        return live[-_REHYDRATE_MAX_FILES:]

    @staticmethod
    def _read_rehydrate_excerpt(path: Path) -> str:
        try:
            if path.suffix.lower() in _REHYDRATE_SKIP_SUFFIXES:
                return ""
            if path.stat().st_size > _REHYDRATE_MAX_BYTES:
                return ""
            with path.open("r", encoding="utf-8", errors="replace") as handle:
                text = handle.read(_REHYDRATE_FILE_CHARS + 1)
        except OSError:
            return ""
        if "\x00" in text:
            return ""
        if len(text) > _REHYDRATE_FILE_CHARS:
            text = text[:_REHYDRATE_FILE_CHARS] + "\n…[truncated]"
        return text

    def _build_post_compact_block(self: Any, snapshot: list[dict[str, Any]]) -> str:
        if not snapshot:
            return ""
        try:
            workdir = Path(self.workdir).resolve()
        except OSError:
            workdir = Path(self.workdir)
        per_file = min(
            _REHYDRATE_FILE_CHARS,
            max(1200, _REHYDRATE_MAX_CHARS // len(snapshot)),
        )
        parts = [
            "<post_compact_files>",
            "以下文件在本会话压缩前被最近读取或修改。为保证连续性，回填了路径和开头片段；"
            "内容可能已过期，需要最新内容或完整上下文时请重新读取文件。",
        ]
        for item in snapshot:
            path = Path(str(item.get("path", "")))
            try:
                label = str(path.relative_to(workdir))
            except ValueError:
                label = str(path)
            action = "修改" if item.get("action") == "modified" else "读取"
            excerpt = self._read_rehydrate_excerpt(path)
            if not excerpt:
                continue
            if len(excerpt) > per_file:
                excerpt = excerpt[:per_file] + "\n…[truncated]"
            fence = "```"
            while fence in excerpt:
                fence += "`"
            parts.extend(
                [
                    "",
                    f"## {label}（{action}）",
                    fence,
                    excerpt.rstrip(),
                    fence,
                ]
            )
        if len(parts) <= 2:
            return ""
        parts.append("</post_compact_files>")
        block = "\n".join(parts)
        return block[:_REHYDRATE_MAX_CHARS + 512]

    def _rehydrate_block(self: Any) -> str | None:
        block = getattr(self, "_post_compact_files_block", None)
        if not block:
            return None
        if time.monotonic() - float(getattr(self, "_post_compact_files_at", 0)) > (
            _REHYDRATE_TTL_SECONDS
        ):
            self._post_compact_files_block = None
            self._post_compact_tokens = 0
            return None
        return block

    def _compact_boundary(self: Any) -> int:
        """Index of the first message to keep, or -1 when no safe cut exists.

        Cutting mid tool-exchange leaves an orphan ``role="tool"`` message whose
        ``assistant(tool_calls)`` partner was summarized away, which every
        OpenAI-compatible endpoint rejects with a 400 — so the cut is pulled
        back to a turn boundary that cannot split a call/result pair.
        """
        keep = max(2, self.cfg.context.keep_recent_messages)
        boundary = len(self.history) - keep
        if boundary <= 0:
            return -1
        for i in range(boundary, len(self.history)):
            if self.history[i].role == "user":
                boundary = i
                break
        while boundary > 0 and (
            self.history[boundary].role == "tool"
            or (boundary - 1 >= 0 and self.history[boundary - 1].tool_calls)
        ):
            boundary -= 1
        return boundary if 0 < boundary < len(self.history) else -1

    async def _maybe_compact(
        self: Any,
        *,
        force: bool = False,
        focus: str = "",
        trigger: str | None = None,
    ):
        """Auto-compact when usage crosses the usable-window water mark.

        ``force=True`` is the recovery path for a provider that already returned
        a context-length error: retry the same deterministic boundary/summary
        once instead of failing the turn. ``focus`` is an optional manual hint
        naming facts/files that must survive compaction. ``trigger`` lets the
        manual and overflow paths share one implementation without mislabeling
        the event.
        """
        usage = self._usage()
        budget = ContextBudget.from_cfg(self.cfg, self._tool_overhead())
        keep = max(2, self.cfg.context.keep_recent_messages)
        if not force and (usage["used"] <= budget.compact_at or len(self.history) <= keep):
            return None
        if len(self.history) <= keep:
            return None
        limit = budget.usable
        boundary = self._compact_boundary()
        if boundary < 0:
            return None
        old_part = self.history[:boundary]
        if all(m.role == "summary" for m in old_part):
            return None
        compactor = self._get_compactor()
        # Cheap, deterministic pass before spending a summary call: old large
        # successful tool outputs become placeholders. This does not drop
        # messages, so no assistant/tool pair can become orphaned.
        from spark.core.compact import microcompact_messages

        old_part, elided = microcompact_messages(old_part)
        clean_focus = (focus or "").strip()[:500]
        summary_text = await compactor.summarize(old_part, focus=clean_focus)
        if not summary_text:
            return None
        summary_msg = ChatMessage(
            role="summary",
            content=f"<conversation_summary>\n{summary_text}\n</conversation_summary>",
        )
        # The cursor must point at the *first retained message*: pointing it at
        # the summary row (which always has the newest id) filters the retained
        # tail out of load_messages() and wipes the recent conversation.
        row_ids = self.store.load_message_ids(self.session_id)
        aligned = len(row_ids) == len(self.history)
        if not aligned:
            logger.warning(
                "session %s: history (%d) and stored rows (%d) are not index-aligned; "
                "compacting in memory only",
                self.session_id,
                len(self.history),
                len(row_ids),
            )
        self.store.append_message(self.session_id, summary_msg)
        if aligned:
            self.store.set_compact_from(self.session_id, row_ids[boundary])
        before_tokens = usage["used"]
        if aligned:
            self._replace_history(self.store.load_messages(self.session_id))
        else:
            self._replace_history([summary_msg, *self.history[boundary:]])
        # Rehydrate the working set once, from the pre-compaction snapshot.
        # The block is bounded again by build_context(); this cache only avoids
        # re-reading files on every subsequent provider round.
        snapshot = self._snapshot_recent_files()
        block = (
            await asyncio.to_thread(self._build_post_compact_block, snapshot)
            if snapshot
            else ""
        )
        self._post_compact_files_block = block or None
        self._post_compact_files_at = time.monotonic()
        rehydrate_tokens = (
            estimate_message_tokens(ChatMessage(role="user", content=block))
            if block
            else 0
        )
        self._post_compact_tokens = rehydrate_tokens
        after_usage = self._usage()
        compacted = {
            "before_tokens": before_tokens,
            "after_tokens": after_usage["used"] + rehydrate_tokens,
            "limit": limit,
            "window": budget.window,
            "usable": budget.usable,
            "compact_at": budget.compact_at,
            "summarized_messages": len(old_part),
            "microcompacted_messages": elided,
            "rehydrate_files": len(snapshot),
            "rehydrate_tokens": rehydrate_tokens,
            "focus": clean_focus,
            "trigger": trigger or ("context_overflow" if force else "threshold"),
            "usage": after_usage,
        }
        self._notify_safe("compaction", {k: v for k, v in compacted.items() if k != "usage"})
        return compacted
