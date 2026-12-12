"""Team tool runtime: declared specialists, sequential/parallel, ledger.

Kept out of ``tool_runner.py`` so the generic tool dispatcher does not grow
with every collaboration mode.  The mixin only uses helpers provided by
``ToolRunnerMixin`` and is mixed into ``AgentLoop`` before it.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from spark.models import ToolCall, ToolResult, TurnEvent

MAX_MEMBER_TOOL_TRACES = 50


def _capture_tool_event(event: TurnEvent, tools_by_index: dict[int, list[dict]]) -> None:
    """Record a child tool result under its member for the read-only canvas."""
    if event.type != "tool_end" or event.tool_call is None:
        return
    data = event.data if isinstance(event.data, dict) else {}
    try:
        index = int(data.get("subtask_index", -1))
    except (TypeError, ValueError):
        return
    if index < 0:
        return
    bucket = tools_by_index.setdefault(index, [])
    if len(bucket) >= MAX_MEMBER_TOOL_TRACES:
        return
    bucket.append(
        {
            "name": event.tool_call.name,
            "ok": bool(event.result.ok) if event.result is not None else False,
        }
    )


class TeamRunnerMixin:
    async def _run_team_tool(
        self: Any, call: ToolCall, message_id: int, approval_label: str,
        started: float, args_summary: str,
    ):
        """Run 2-4 declared specialists as one auditable team.

        Parallel is the default and requires disjoint briefs (members cannot
        talk to each other).  Sequential passes each finished summary into the
        next member's prompt, which is the supported way to express a
        dependency.  Either way the parent writes a ledger under
        ``.spark/teams/<id>.json``; children never read it directly.
        """
        from spark.teams import (
            TeamSpecError,
            build_member_prompt,
            collect_team_spec,
            new_team_id,
            utc_now,
            write_team_ledger,
        )

        team_id = new_team_id()
        started_at = utc_now()
        entries: list[dict[str, Any]] = []
        tools_by_index: dict[int, list[dict]] = {}
        errors: list[str] = []
        ledger_rel = ""
        ledger_error = ""

        try:
            spec = collect_team_spec(Path(self.workdir), call.arguments)
        except TeamSpecError as exc:
            result = ToolResult(ok=False, payload={"error": str(exc)})
            self._finish_tool_execution(
                call, result, started, args_summary
            )
            await self._persist_tool(call, message_id, result, approval_label)
            yield TurnEvent(type="tool_end", tool_call=call, result=result)
            return

        yield TurnEvent(
            type="team_start",
            data={
                "team_id": team_id,
                "goal": spec.goal,
                "mode": spec.mode,
                "members": [
                    {
                        "index": member.index,
                        "agent": member.agent.name,
                        "brief": member.brief[:200],
                    }
                    for member in spec.members
                ],
            },
        )

        if spec.mode == "parallel":
            raw_items = [
                (build_member_prompt(spec, member), member.agent)
                for member in spec.members
            ]
            (
                prompts,
                system_extras,
                allowlists,
                denylists,
                models,
            ) = self._parallel_task_params(raw_items)
            summaries_by_index: dict[int, str] = {}
            usages_by_index: dict[int, dict[str, Any]] = {}
            retries_by_index: dict[int, dict[str, Any]] = {}
            async for sub_event in self.spawn_subtasks_parallel(
                prompts,
                system_extras=system_extras,
                tools_allowlists=allowlists,
                denied_tool_lists=denylists,
                models=models,
                agent_names=[member.agent.name for member in spec.members],
                team_id=team_id,
            ):
                if sub_event.type == "subtask_end":
                    index = int((sub_event.data or {}).get("index", -1))
                    summaries_by_index[index] = str(
                        (sub_event.data or {}).get("summary") or ""
                    )
                    raw_usage = (sub_event.data or {}).get("usage")
                    if isinstance(raw_usage, dict):
                        usages_by_index[index] = dict(raw_usage)
                if sub_event.type == "subtask_retry":
                    index = int((sub_event.data or {}).get("index", -1))
                    retries_by_index[index] = dict(sub_event.data or {})
                _capture_tool_event(sub_event, tools_by_index)
                # Only forward the known child events; each child's turn_end
                # must not terminate the parent turn.
                if sub_event.type in self._SUBTASK_FORWARD_TYPES:
                    yield sub_event

            for member in spec.members:
                summary = summaries_by_index.get(member.index, "")
                error = (
                    summary
                    if summary.startswith("subtask failed:")
                    else ""
                )
                entries.append(
                    {
                        "index": member.index,
                        "summary": summary,
                        "ok": bool(summary.strip()) and not error,
                        "error": error,
                        "usage": usages_by_index.get(member.index, {}),
                        "tools": tools_by_index.get(member.index, []),
                        **(
                            {"retry": retries_by_index[member.index]}
                            if member.index in retries_by_index
                            else {}
                        ),
                    }
                )
        else:
            prior: list[tuple[Any, str]] = []
            for member in spec.members:
                prompt = build_member_prompt(
                    spec, member, prior_summaries=prior
                )
                (
                    prompt,
                    system_extra,
                    allowlist,
                    denied,
                    model,
                ) = self._single_task_params((prompt, member.agent))
                yield TurnEvent(
                    type="subtask_start",
                    data={
                        "index": member.index,
                        "prompt": member.brief[:200],
                        "total": len(spec.members),
                        "agent": member.agent.name,
                        "team_id": team_id,
                    },
                )
                member_summaries: list[str] = []
                member_errors: list[str] = []
                member_usages: list[dict[str, Any]] = []
                member_retry: dict[str, Any] | None = None
                try:
                    async for sub_event in self._forward_subtask_events(
                        self.spawn_subtask(
                            prompt,
                            system_extra=system_extra,
                            tools_allowlist=allowlist,
                            denied_tools=denied,
                            model=model,
                        ),
                        member_summaries,
                        member_errors,
                        member_usages,
                    ):
                        if sub_event.type == "subtask_retry":
                            member_retry = dict(sub_event.data or {})
                        if (
                            sub_event.type in {"tool_start", "tool_end"}
                            and sub_event.data is None
                        ):
                            sub_event = sub_event.model_copy(
                                update={
                                    "data": {
                                        "subtask_index": member.index,
                                        "team_id": team_id,
                                    }
                                }
                            )
                        _capture_tool_event(sub_event, tools_by_index)
                        yield sub_event
                except Exception as exc:
                    # A broken sequential member must not erase the members
                    # that already finished; record it and continue the chain.
                    member_errors.append(str(exc))
                summary = member_summaries[-1] if member_summaries else ""
                error = member_errors[-1] if member_errors else ""
                if summary.startswith("subtask failed:"):
                    error = summary
                entries.append(
                    {
                        "index": member.index,
                        "summary": summary,
                        "ok": bool(summary.strip()) and not error,
                        "error": error,
                        "usage": member_usages[-1] if member_usages else {},
                        "tools": tools_by_index.get(member.index, []),
                        **({"retry": member_retry} if member_retry else {}),
                    }
                )
                yield TurnEvent(
                    type="subtask_end",
                    data={
                        "index": member.index,
                        "summary": summary,
                        "agent": member.agent.name,
                        "team_id": team_id,
                        "usage": member_usages[-1] if member_usages else {},
                    },
                )
                prior.append((member, summary))

        for entry in entries:
            if not entry["ok"]:
                member = spec.members[entry["index"]]
                errors.append(
                    f"{member.agent.name}: "
                    f"{entry['error'] or 'no output'}"
                )

        usage_total: dict[str, float | int] = {}
        for entry in entries:
            for key, value in (entry.get("usage") or {}).items():
                if isinstance(value, (int, float)) and not isinstance(value, bool):
                    usage_total[key] = usage_total.get(key, 0) + value

        try:
            ledger_path = write_team_ledger(
                Path(self.workdir),
                team_id=team_id,
                spec=spec,
                entries=entries,
                errors=errors,
                started_at=started_at,
                finished_at=utc_now(),
            )
            ledger_rel = f".spark/teams/{ledger_path.name}"
        except Exception as exc:  # ledger failure must not erase the work
            ledger_error = str(exc)

        yield TurnEvent(
            type="team_end",
            data={
                "team_id": team_id,
                "mode": spec.mode,
                "members": [
                    {
                        "index": entry["index"],
                        "agent": spec.members[entry["index"]].agent.name,
                        "ok": entry["ok"],
                    }
                    for entry in entries
                ],
                "ledger": ledger_rel,
                "errors": errors,
                "usage": usage_total,
            },
        )

        payload: dict[str, Any] = {
            "team_id": team_id,
            "goal": spec.goal,
            "mode": spec.mode,
            "members": [
                {
                    "index": entry["index"],
                    "agent": spec.members[entry["index"]].agent.name,
                    "ok": entry["ok"],
                    "summary": entry["summary"],
                    "usage": entry.get("usage", {}),
                    "tools": entry.get("tools", []),
                    **({"error": entry["error"]} if entry["error"] else {}),
                }
                for entry in entries
            ],
            "usage": usage_total,
            "ledger": ledger_rel,
            "ledger_note": "server-side audit record; child tools cannot read .spark",
        }
        if errors:
            payload["error"] = "; ".join(errors)
        if ledger_error:
            payload["ledger_error"] = ledger_error
        result = ToolResult(ok=not errors and not ledger_error, payload=payload)
        self._finish_tool_execution(call, result, started, args_summary)
        await self._persist_tool(call, message_id, result, approval_label)
        yield TurnEvent(type="tool_end", tool_call=call, result=result)
