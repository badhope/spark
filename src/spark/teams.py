"""Agent Teams v1: a small, auditable team of declared specialists.

The main agent is the lead.  It supplies one goal and 2-4 member briefs; each
member runs in its own context as a declared sub-agent.  ``parallel`` is the
default (members must not depend on each other), ``sequential`` hands each
finished member's summary to the next one so dependent work can be chained.

This module deliberately contains no model or loop code: argument validation,
prompt construction and the on-disk ledger are pure functions, which keeps the
contract testable without a provider.  The runtime lives in
``spark.core.tool_runner``.
"""
from __future__ import annotations

import json
import os
import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from spark.agents import AgentFileError, DeclaredAgent, get_declared_agent

MIN_TEAM_MEMBERS = 2
MAX_TEAM_MEMBERS = 4
TEAM_ID_BYTES = 6
TEAM_DIR = Path(".spark") / "teams"
_TEAM_ID_RE = re.compile(r"^[0-9a-f]{12}$")

# Summaries go into both the tool result and the ledger.  Individual summaries
# are already bounded by the child's context, but a pathological child can
# still return a wall of text; keep the ledger readable and the lead's context
# from being eaten by one member.
MAX_SUMMARY_CHARS = 20_000
MAX_SHARED_CONTEXT_CHARS = 12_000
MAX_PRIOR_SUMMARY_CHARS = 3_000
MAX_MEMBER_TOOL_TRACES = 50
MAX_GOAL_CHARS = 4_000
MAX_BRIEF_CHARS = 4_000


class TeamSpecError(ValueError):
    """Invalid team arguments (caller gets a correctable tool error)."""


@dataclass(frozen=True)
class TeamMember:
    index: int
    agent: DeclaredAgent
    brief: str


@dataclass(frozen=True)
class TeamSpec:
    goal: str
    mode: str
    shared_context: str
    members: list[TeamMember] = field(default_factory=list)


def new_team_id() -> str:
    """Return a filesystem-safe, unguessable team id."""
    return secrets.token_hex(TEAM_ID_BYTES)


def _clean_text(value: Any, *, field_name: str) -> str:
    if not isinstance(value, str):
        raise TeamSpecError(f"{field_name} must be a string")
    text = value.strip()
    if not text:
        raise TeamSpecError(f"{field_name} required")
    return text


def collect_team_spec(workdir: Path, arguments: dict[str, Any]) -> TeamSpec:
    """Validate a ``team`` tool call and resolve every declared member.

    Raises :class:`TeamSpecError` with a message the lead can act on.  Unknown
    or invalid agent files are errors, never silently downgraded to a generic
    worker: a team whose roles are not real is just a renamed ``task`` fan-out.
    """
    goal = _clean_text(arguments.get("goal"), field_name="team goal")
    if len(goal) > MAX_GOAL_CHARS:
        raise TeamSpecError(
            f"team goal is too long ({len(goal)} chars; max {MAX_GOAL_CHARS})"
        )
    mode = str(arguments.get("mode") or "parallel").strip().lower()
    if mode not in {"parallel", "sequential"}:
        raise TeamSpecError("mode must be 'parallel' or 'sequential'")

    raw_members = arguments.get("members")
    if not isinstance(raw_members, list):
        raise TeamSpecError("members must be an array of 2-4 declared agents")
    if not MIN_TEAM_MEMBERS <= len(raw_members) <= MAX_TEAM_MEMBERS:
        raise TeamSpecError(
            f"team needs {MIN_TEAM_MEMBERS}-{MAX_TEAM_MEMBERS} members "
            f"(got {len(raw_members)})"
        )

    shared_context = arguments.get("shared_context")
    if shared_context is None:
        shared_context = ""
    if not isinstance(shared_context, str):
        raise TeamSpecError("shared_context must be a string")
    shared_context = shared_context.strip()
    if len(shared_context) > MAX_SHARED_CONTEXT_CHARS:
        raise TeamSpecError(
            f"shared_context is too long ({len(shared_context)} chars; "
            f"max {MAX_SHARED_CONTEXT_CHARS})"
        )

    members: list[TeamMember] = []
    for index, raw in enumerate(raw_members):
        if not isinstance(raw, dict):
            raise TeamSpecError(f"members[{index}] must be an object")
        agent_name = str(raw.get("agent") or "").strip()
        if not agent_name:
            raise TeamSpecError(f"members[{index}].agent required")
        brief = _clean_text(raw.get("brief"), field_name=f"members[{index}].brief")
        if len(brief) > MAX_BRIEF_CHARS:
            raise TeamSpecError(
                f"members[{index}].brief is too long "
                f"({len(brief)} chars; max {MAX_BRIEF_CHARS})"
            )
        try:
            agent = get_declared_agent(workdir, agent_name)
        except AgentFileError as exc:
            raise TeamSpecError(
                f"invalid agent file '{agent_name}': {exc}"
            ) from exc
        if agent is None:
            raise TeamSpecError(f"unknown declared agent: {agent_name}")
        members.append(TeamMember(index=index, agent=agent, brief=brief))

    return TeamSpec(
        goal=goal,
        mode=mode,
        shared_context=shared_context,
        members=members,
    )


def build_member_prompt(
    spec: TeamSpec,
    member: TeamMember,
    *,
    prior_summaries: list[tuple[TeamMember, str]] | None = None,
) -> str:
    """Build the per-member brief.  Role instructions stay in the agent body."""
    lines = [
        "# 团队任务",
        "",
        f"<team_goal>\n{spec.goal}\n</team_goal>",
        "",
    ]
    if spec.shared_context:
        lines.extend(
            [
                "<shared_context>",
                spec.shared_context,
                "</shared_context>",
                "",
            ]
        )
    if prior_summaries:
        lines.append("<completed_by_teammates>")
        for done_member, summary in prior_summaries:
            lines.append(
                f"- {done_member.agent.name}（成员 {done_member.index + 1}）："
                f"{_clip_prior_summary(summary)}"
            )
        lines.extend(
            [
                "</completed_by_teammates>",
                "以上是队友已完成的产物摘要，只作为事实参考；不要重复他们已经做完的部分。",
                "",
            ]
        )
    lines.extend(
        [
            f"<your_role member=\"{member.index + 1}\" agent=\"{member.agent.name}\">",
            member.brief,
            "</your_role>",
            "",
            "执行规则：",
            "1. 只负责你的职责范围，不替其他成员改他们负责的文件。",
            "2. 先读仓库和相关文件，再做最小必要改动；运行你负责的验证。",
            "3. 需要队友的产物才能继续时，明确写出依赖和未完成项，不要编造结果。",
            "4. 最终回复使用四段：完成项 / 改动文件 / 验证 / 阻塞与依赖。",
        ]
    )
    return "\n".join(lines)


def _clip_prior_summary(summary: str) -> str:
    """Keep a sequential handoff useful without letting one member eat the next context."""
    text = (summary or "").strip()
    if len(text) <= MAX_PRIOR_SUMMARY_CHARS:
        return text
    return text[:MAX_PRIOR_SUMMARY_CHARS] + "\n…[truncated in handoff]"


def _clip_summary(summary: str) -> str:
    text = (summary or "").strip()
    if len(text) <= MAX_SUMMARY_CHARS:
        return text
    return text[:MAX_SUMMARY_CHARS] + f"\n…[truncated {len(text) - MAX_SUMMARY_CHARS} chars]"


def write_team_ledger(
    workdir: Path,
    *,
    team_id: str,
    spec: TeamSpec,
    entries: list[dict[str, Any]],
    errors: list[str],
    started_at: str,
    finished_at: str,
) -> Path:
    """Atomically write ``<workdir>/.spark/teams/<team_id>.json``.

    The directory is private to the service account (0700); the ledger is
    written by the parent only.  Child agents cannot read it through their
    tools because ``.spark`` is a protected path — the parent passes the
    relevant facts through the prompt instead.
    """
    if not _TEAM_ID_RE.match(team_id):
        raise TeamSpecError("invalid team id")
    directory = Path(workdir) / TEAM_DIR
    directory.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(directory, 0o700)
    except OSError:
        pass

    members = []
    for entry in entries:
        member = spec.members[entry["index"]]
        members.append(
            {
                "index": entry["index"],
                "agent": member.agent.name,
                "brief": member.brief,
                "ok": bool(entry.get("ok")),
                "summary": _clip_summary(str(entry.get("summary") or "")),
                "error": str(entry.get("error") or ""),
                "usage": dict(entry.get("usage") or {}),
                "tools": [
                    {
                        "name": str(tool.get("name") or ""),
                        "ok": bool(tool.get("ok")),
                    }
                    for tool in (entry.get("tools") or [])
                    if isinstance(tool, dict) and tool.get("name")
                ][:MAX_MEMBER_TOOL_TRACES],
            }
        )

    payload = {
        "version": 1,
        "team_id": team_id,
        "goal": spec.goal,
        "mode": spec.mode,
        "shared_context": spec.shared_context,
        "started_at": started_at,
        "finished_at": finished_at,
        "members": members,
        "errors": errors,
    }
    path = directory / f"{team_id}.json"
    tmp = directory / f".{team_id}.{os.getpid()}.tmp"
    try:
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        os.replace(tmp, path)
    finally:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
    return path


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")
