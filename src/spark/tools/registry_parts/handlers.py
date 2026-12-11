"""ToolRegistry interactive tool handlers."""

from __future__ import annotations

from typing import Any

from spark.models import ToolCall, ToolResult
from spark.tools.registry_parts._surface import RegistryMixinSurface


class HandlersMixin(RegistryMixinSurface):
    """Special-case handlers for interaction and background tools."""

    async def _handle_ask_user(self, arguments: dict[str, Any]) -> ToolResult:
        """Block until the user answers, or explain that this surface cannot ask."""
        question = str(arguments.get("question") or "").strip()
        if not question:
            return ToolResult(ok=False, payload={"error": "question is required"})
        raw_options = arguments.get("options")
        options = (
            [str(o).strip() for o in raw_options if str(o).strip()]
            if isinstance(raw_options, list)
            else []
        )
        asker = self.ctx.question_asker
        if asker is None:
            return ToolResult(
                ok=False,
                payload={
                    "error": "no interactive channel on this surface",
                    "hint": "ask in your final message instead, or state the assumption you took",
                },
            )
        try:
            answer = await asker(question, options)
        except Exception as exc:  # noqa: BLE001 - surface, never crash the turn
            return ToolResult(ok=False, payload={"error": f"question failed: {exc}"})
        if not answer:
            return ToolResult(ok=False, payload={"error": "user dismissed the question"})
        return ToolResult(ok=True, payload={"question": question, "answer": answer})


    def _handle_update_plan(self, arguments: dict[str, Any]) -> ToolResult:
        steps = arguments.get("steps")
        if not isinstance(steps, list):
            return ToolResult(ok=False, payload={"error": "steps must be a list"})
        clean: list[dict[str, Any]] = []
        for step in steps:
            if not isinstance(step, dict) or not str(step.get("title", "")).strip():
                continue
            status = step.get("status", "pending")
            clean.append({
                "title": str(step["title"]).strip(),
                "status": status if status in {"pending", "in_progress", "completed"} else "pending",
            })
        self.plan = clean
        return ToolResult(ok=True, payload={"steps": clean})


    def _handle_load_skill(self, arguments: dict[str, Any]) -> ToolResult:
        from pathlib import Path as _Path

        from spark.skills import discover_skills, format_skill_invocation

        name = arguments.get("name", "")
        skills = discover_skills(_Path(self.ctx.sandbox.root))
        for s in skills:
            if s.name == name:
                return ToolResult(ok=True, payload={"content": format_skill_invocation(s)})
        return ToolResult(ok=False, payload={"error": f"skill not found: {name}"})


    async def _handle_task(self, call: ToolCall) -> ToolResult:
        """Placeholder: task tool is handled specially by AgentLoop before reach here."""
        return ToolResult(ok=False, payload={"error": "task should be intercepted by AgentLoop"})


    async def _handle_team(self, call: ToolCall) -> ToolResult:
        """Placeholder: team tool is handled specially by AgentLoop before reach here."""
        return ToolResult(ok=False, payload={"error": "team should be intercepted by AgentLoop"})

