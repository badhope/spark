from __future__ import annotations

import importlib
import logging
import re
import sys
import time
from importlib.resources import files
from pathlib import Path

from spark.capabilities import effective_context_limit
from spark.config import SparkConfig
from spark.core.context_budget import (
    ContextBudget,
    ContextBuild,
    ContextSegment,
    shrink_text,
)
from spark.core.tokens import estimate_message_tokens, estimate_tokens
from spark.models import ChatMessage
from spark.sandbox import safe_bare_filename
from spark.skills import discover_skills, inject_skills

logger = logging.getLogger(__name__)


def load_system_prompt() -> str:
    return files("spark.prompts").joinpath("system.md").read_text(encoding="utf-8")


def load_local_system_prompt() -> str:
    """Compact prompt for 1B-class local GGUF models.

    The full agent prompt plus skills/repo-map/tool schemas is several thousand
    tokens; a 1B model starts ignoring instructions and inventing tool results.
    Keep identity, tool discipline and workdir safety, drop the optional
    discovery blocks.
    """
    return files("spark.prompts").joinpath("system_local.md").read_text(encoding="utf-8")


# 项目指令文件生态（2024→2026 事实标准）：
# * 根层：AGENTS.md（agents.md / agentsstandard.com 规范）与 CLAUDE.md（Anthropic）并列加载
# * 全局层：~/.agents/{AGENTS.md,CLAUDE.md} —— 用户级跨项目约定
# * 子目录层：workdir 内嵌套目录的 AGENTS.md/CLAUDE.md（Claude Code memory hierarchy 语义）
_GLOBAL_AGENTS_DIR = Path.home() / ".agents"
_INSTRUCTION_NAMES = ("AGENTS.md", "CLAUDE.md")
_MAX_INSTRUCTION_DEPTH = 3
_MAX_INSTRUCTION_FILES = 20
_MAX_INSTRUCTION_TOTAL_CHARS = 16000
_RULES_DIR = ".spark/rules"


def _read_instruction(path: Path, *, inside_workdir: Path | None) -> str | None:
    """安全读取单个指令文件：UTF-8、symlink 解析后必须仍在 workdir 内
    （全局层跳过该校验）、超长截断。返回文本或 None。"""
    if inside_workdir is not None:
        try:
            resolved = path.resolve()
        except OSError:
            return None
        if not resolved.is_relative_to(inside_workdir) or not resolved.is_file():
            return None
    elif not path.is_file():
        return None
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    if not text.strip():
        return None
    return text[: _MAX_INSTRUCTION_TOTAL_CHARS // 2]


def _walk_dirs(top: Path, max_depth: int):
    """深度受限目录遍历，产出 (dir_path, depth)。不跟随 symlink。"""
    stack = [(top, 0)]
    while stack:
        current, depth = stack.pop()
        yield current, depth
        if depth >= max_depth:
            continue
        try:
            entries = sorted(current.iterdir(), key=lambda p: p.name)
        except OSError:
            continue
        for e in entries:
            if e.is_dir() and not e.is_symlink():
                stack.append((e, depth + 1))


def load_agents_md(workdir: Path, cfg: SparkConfig) -> str | None:
    """加载项目指令（AGENTS.md/CLAUDE.md 生态）。

    三级叠加：~/.agents/ 全局 → workdir 根（配置指定名 + CLAUDE.md）→
    workdir 内嵌套目录（深度 ≤3、最多 20 个文件）。全部内容以
    ``## <路径>`` 标注来源后拼接，总量上限 16k 字符。任一阶段为空则跳过；
    完全无文件时返回 None（上游保持既有 <project_instructions> 包裹行为）。
    路径逃逸防护保留：配置名含 ``../`` 或分隔符时该名称被跳过（测试语义不变）。
    """
    chunks: list[str] = []
    base = workdir.resolve()
    seen: set[str] = set()

    def add(path: Path, inside: bool) -> None:
        nonlocal chunks
        key = str(path.resolve()) if inside else str(path)
        if key in seen:
            return
        seen.add(key)
        text = _read_instruction(path, inside_workdir=base if inside else None)
        if text:
            chunks.append(f"## {path}\n{text}")

    # 1) 全局层
    for name in _INSTRUCTION_NAMES:
        add(_GLOBAL_AGENTS_DIR / name, inside=False)

    # 2) 根层
    root_names = set(_INSTRUCTION_NAMES)
    cfg_name = (cfg.context.agents_md or "").strip()
    if cfg_name and safe_bare_filename(cfg_name):
        root_names.add(cfg_name)
    for name in root_names:
        add(base / name, inside=True)

    # 2b) `.spark/rules/*.md`：项目级规则，按文件名稳定排序。所有内容仍走
    # `_read_instruction` 的 symlink/workdir 校验，规则文件不能把模型引到工作区外。
    rules_dir = base / _RULES_DIR
    if rules_dir.is_dir():
        try:
            rule_files = sorted(
                p for p in rules_dir.iterdir()
                if p.is_file() and not p.is_symlink() and p.suffix.lower() == ".md"
            )
        except OSError:
            rule_files = []
        for rule in rule_files:
            add(rule, inside=True)

    # 3) 子目录层
    counted = 0
    for root, depth in _walk_dirs(base, _MAX_INSTRUCTION_DEPTH):
        if depth == 0:
            continue
        rel = root.relative_to(base)
        if rel.parts and rel.parts[0] in {
            ".git",
            "node_modules",
            "vendor",
            "dist",
            "build",
            "__pycache__",
            ".venv",
            ".tox",
            ".spark",
            ".agents",
        }:
            continue
        for name in _INSTRUCTION_NAMES:
            if counted >= _MAX_INSTRUCTION_FILES:
                break
            p = Path(root) / name
            if p.is_file():
                add(p, inside=True)
                counted += 1

    if not chunks:
        return None
    text = "\n\n".join(chunks)
    if len(text) > _MAX_INSTRUCTION_TOTAL_CHARS:
        text = text[:_MAX_INSTRUCTION_TOTAL_CHARS]
        text += (
            "\n\n[Spark] project instructions truncated at "
            f"{_MAX_INSTRUCTION_TOTAL_CHARS} chars; split AGENTS.md or "
            f"{_RULES_DIR}/*.md."
        )
    return text


_ENV_BLOCK_CACHE: list[str] = []


def environment_block(workdir: Path) -> str:
    """Host platform plus the runtimes that are actually installed.

    The prompt used to assert a Linux toolchain unconditionally, so on Windows
    every command the model issued started with a `python3`/`pip3` that does not
    exist there. Probed once per process: PATH contents do not depend on the
    workdir, and each probe spawns a subprocess.
    """
    if _ENV_BLOCK_CACHE:
        return _ENV_BLOCK_CACHE[0]
    detect_env = importlib.import_module("spark.tools.shell").detect_env  # deferred

    detected = detect_env(workdir)
    runtime_text = (
        ", ".join(f"{name} {version}" for name, version in sorted(detected.items()))
        or "none detected on PATH"
    )
    block = (
        "## Detected environment\n"
        f"Platform: {sys.platform}. Use the runtimes listed below with exactly these "
        f"names; do not assume a POSIX toolchain. Detected: {runtime_text}"
    )
    _ENV_BLOCK_CACHE.append(block)
    return block


MODE_HINTS = {
    "sandbox-only": "Access mode: sandbox-only. You can read files inside the workdir and plan, but shell execution and file writes are disabled. Focus on analysis, exploration and recommendations.",
    "workspace": "Access mode: workspace. You may read/write files and run shell commands inside the workdir only. Operations escaping the workdir or touching protected paths (including Spark's own source tree and its config under ~/.spark) are blocked.",
    "full-access": "Access mode: full-access. You may operate beyond the workdir, except protected system paths and the Spark agent's own code. Use with care.",
    "unrestricted": "Access mode: unrestricted. All safeguards are off, including protection of Spark's own code and configuration. Any operation is permitted. Be deliberate: mistakes here can damage the agent itself.",
}


_SYSTEM_PROMPT_CACHE: dict[tuple, tuple[float, str]] = {}
_SYSTEM_PROMPT_TTL_SEC = 30.0


def _system_prompt_key(workdir: Path, cfg: SparkConfig) -> tuple:
    return (
        str(Path(workdir).resolve()),
        str(getattr(cfg.provider, "name", "")),
        str(getattr(cfg.agent, "sandbox_mode", "")),
        getattr(cfg.agent, "system_prompt", "") or "",
        bool(getattr(cfg.agent, "chat_only", False)),
        str(cfg.context.agents_md or ""),
        bool(getattr(cfg.context, "repo_map_enabled", True)),
        int(getattr(cfg.context, "repo_map_max_chars", 0) or 0),
    )


def invalidate_system_prompt_cache() -> None:
    """写操作/配置变更后调用：下次取用重算（含仓库地图、技能与子代理发现）。"""
    _SYSTEM_PROMPT_CACHE.clear()


def system_prompt(workdir: Path, cfg: SparkConfig) -> str:
    """The single system message: base prompt + workdir + environment + mode + skills.

    Shared by :func:`build_messages` and :func:`history_token_usage` so the token
    estimate can never be computed against a different prompt than the one sent.

    按 (workdir, 沙盒模式, 自定义提示, agents_md, repo_map 配置) 缓存，30 秒
    TTL；写工具执行后由 :class:`~spark.core.loop.AgentLoop` 主动调
    :func:`invalidate_system_prompt_cache`，避免每个工具回环都全仓重扫。
    """
    key = _system_prompt_key(workdir, cfg)
    now = time.monotonic()
    hit = _SYSTEM_PROMPT_CACHE.get(key)
    if hit is not None and hit[0] > now:
        return hit[1]
    text = _build_system_prompt(workdir, cfg)
    _SYSTEM_PROMPT_CACHE.clear()  # 单条目缓存：workdir/配置切换时不膨胀
    _SYSTEM_PROMPT_CACHE[key] = (now + _SYSTEM_PROMPT_TTL_SEC, text)
    return text


def _build_system_prompt(workdir: Path, cfg: SparkConfig) -> str:
    local_provider = str(getattr(cfg.provider, "name", "")) == "llama_cpp"
    # 用户自定义系统提示词：cfg.agent.system_prompt 非空时覆盖默认 prompts/system.md
    custom_prompt = getattr(cfg.agent, "system_prompt", "") or ""
    if getattr(cfg.agent, "chat_only", False):
        # Member chat: the custom prompt is the complete system message. Do not
        # append workdir, environment, repo map, skills, subagents or AGENTS.md.
        return custom_prompt.strip()
    if custom_prompt.strip():
        base = custom_prompt.strip()
    elif local_provider:
        base = load_local_system_prompt().strip()
    else:
        base = load_system_prompt()
    text = base + f"\n\nWorkdir: {workdir.resolve()}"
    text += f"\n\n{environment_block(workdir)}"
    mode_hint = MODE_HINTS.get(getattr(cfg.agent, "sandbox_mode", "workspace"))
    if mode_hint:
        text += f"\n{mode_hint}"
    if local_provider:
        # 1B 级模型对长提示中的技能目录、子代理清单和仓库地图不敏感，反而
        # 容易忽略“先调用工具”的主指令；保留工具本身，砍掉这些发现型区块。
        return text
    text = inject_skills(text, discover_skills(workdir))
    # P1-4: 声明式子代理（.claude/agents/*.md，文件即 subagent）
    from spark.agents import discover_declared_agents, inject_subagents

    text = inject_subagents(text, discover_declared_agents(workdir))
    # P0-10: repo-map 代码索引（aider 范式）——树里符号定位，减少全仓读取
    if getattr(cfg.context, "repo_map_enabled", True):
        try:
            from spark.repo_map import RepoMapConfig, build_repo_map

            repo_map = build_repo_map(
                workdir,
                RepoMapConfig(max_chars=cfg.context.repo_map_max_chars),
            )
            if repo_map:
                text += f"\n\n{repo_map}"
        except Exception:
            # 索引失败不影响主流程：静默降级（地图是增强，不是依赖）
            logger.debug("repo_map generation failed", exc_info=True)
    return text


def trim_recent(recent: list[ChatMessage], budget_chars: int) -> list[ChatMessage]:
    """Char-budget trimming from the newest message backwards.

    Budget is counted in characters (``context.history_budget_chars``), per
    message: body length plus serialised tool-call arguments. The newest
    message is always kept so a turn is never handed an empty history.

    Lives here rather than in ``core.compact`` so building messages never
    imports the summariser stack (litellm + llama_index cost ~1.7 s at import).
    """
    kept: list[ChatMessage] = []
    used = 0
    for msg in reversed(recent):
        size = len(msg.content or "") + sum(
            len(str(c.arguments)) for c in (msg.tool_calls or [])
        )
        if used + size > budget_chars and kept:
            break
        kept.append(msg)
        used += size
    kept.reverse()
    return kept


def _units(messages: list[ChatMessage]) -> tuple[list[list[ChatMessage]], list[ChatMessage]]:
    """Group assistant tool calls with their results so a cut never orphans a tool row."""
    units: list[list[ChatMessage]] = []
    orphans: list[ChatMessage] = []
    i = 0
    while i < len(messages):
        msg = messages[i]
        if msg.role == "assistant" and msg.tool_calls:
            unit = [msg]
            i += 1
            while i < len(messages) and messages[i].role == "tool":
                unit.append(messages[i])
                i += 1
            units.append(unit)
            continue
        if msg.role == "tool":
            orphans.append(msg)
            i += 1
            continue
        units.append([msg])
        i += 1
    return units, orphans


def _tool_token_allocations(lengths: list[int], total_cap: int) -> list[int]:
    """Water-fill a total token budget: short results first, big ones share rest."""
    if not lengths:
        return []
    remaining = max(0, int(total_cap))
    allocations = [0] * len(lengths)
    order = sorted(range(len(lengths)), key=lengths.__getitem__)
    for pos, idx in enumerate(order):
        share = remaining // max(1, len(order) - pos)
        allocation = min(lengths[idx], share)
        allocations[idx] = allocation
        remaining = max(0, remaining - allocation)
    return allocations


def _shrink_tool_messages(
    messages: list[ChatMessage], cap: int, total_cap: int | None = None
) -> tuple[list[ChatMessage], int]:
    """Clip each tool payload to a per-message budget; optionally cap the batch.

    The per-message cap stops one huge result from eating the window. The total
    cap stops *many* parallel results from multiplying that share. Small results
    keep their full text (water-fill), so a read-only fan-out does not become a
    pile of identical truncation notices.
    """
    clipped = 0
    allocations = None
    if total_cap is not None:
        lengths = [
            estimate_tokens(m.content or "") if m.role == "tool" and m.content else 0
            for m in messages
        ]
        if sum(lengths) > total_cap:
            allocations = _tool_token_allocations(lengths, total_cap)
    out: list[ChatMessage] = []
    for index, msg in enumerate(messages):
        if msg.role == "tool" and msg.content:
            limit = cap
            if allocations is not None:
                limit = min(limit, allocations[index])
            shorter = shrink_text(msg.content, limit)
            if shorter != msg.content:
                clipped += 1
                msg = msg.model_copy(update={"content": shorter})
        out.append(msg)
    return out, clipped


_SUMMARY_SECTIONS = (
    "Objective",
    "Important Details",
    "Work State",
    "Next Move",
    "Relevant Files",
)
_SUMMARY_HEADING_RE = re.compile(
    r"(?m)^##[ \t]*("
    + "|".join(re.escape(section) for section in _SUMMARY_SECTIONS)
    + r")[ \t]*\r?$"
)


def _split_summary_for_budget(text: str) -> tuple[str, list[tuple[str, str]]]:
    """Split a structured summary into preamble and ordered sections."""
    raw = (text or "").strip()
    matches = list(_SUMMARY_HEADING_RE.finditer(raw))
    if not matches:
        return raw, []
    preamble = raw[: matches[0].start()].strip()
    sections: list[tuple[str, str]] = []
    for i, match in enumerate(matches):
        end = matches[i + 1].start() if i + 1 < len(matches) else len(raw)
        sections.append((match.group(1), raw[match.end() : end].strip()))
    return preamble, sections


def _shrink_section_text(body: str, max_tokens: int) -> str:
    """Clip a summary section without cutting a bullet/path in half.

    ``shrink_text`` is character based (80% head / 20% tail), which turns
    ``- src/spark/core/context.py`` into ``- src/spark/core/`` + ``r.tsx``.
    Sections are line-oriented (bullets, file lists, steps), so keep whole
    lines first and only fall back to character clipping for a single long
    paragraph.
    """
    value = str(body or "")
    if not value or max_tokens <= 0:
        return ""
    if estimate_tokens(value) <= max_tokens:
        return value
    lines = [line for line in value.splitlines() if line.strip()]
    if len(lines) <= 1:
        return shrink_text(value, max_tokens, marker="\n…[section clipped]…")
    marker = "\n…[section clipped]…"
    marker_tokens = estimate_tokens(marker)
    budget = max(0, max_tokens - marker_tokens)
    if budget <= 0:
        return marker.strip()
    kept: list[str] = []
    used = 0
    for line in lines:
        line_tokens = estimate_tokens(line + "\n")
        if used + line_tokens > budget:
            break
        kept.append(line)
        used += line_tokens
    tail = lines[-1]
    if tail not in kept:
        tail_tokens = estimate_tokens(tail + "\n")
        if used + tail_tokens <= budget:
            kept.append(tail)
            used += tail_tokens
    if not kept:
        # A single line is longer than the whole allocation: preserve its
        # beginning rather than returning only the marker.
        return shrink_text(lines[0], max_tokens, marker="…")
    clipped = "\n".join(kept)
    if len(kept) < len(lines):
        clipped += marker
    return clipped


def shrink_structured_summary(text: str, max_tokens: int) -> str:
    """Budget a 5-section summary per section instead of head/tail clipping.

    The old ``shrink_text`` kept 80% head and 20% tail, which cut
    ``Next Move`` / ``Relevant Files`` first because they sit at the end of
    every compact summary. Here every section gets a floor, then the remaining
    budget is shared by section size, so the actionable tail survives.
    """
    value = str(text or "")
    if not value or max_tokens <= 0:
        return "" if value else value
    if estimate_tokens(value) <= max_tokens:
        return value

    preamble, sections = _split_summary_for_budget(value)
    if not sections:
        return shrink_text(value, max_tokens)

    heading_text = "\n\n".join(f"## {name}" for name, _ in sections)
    heading_tokens = estimate_tokens(heading_text)
    preamble_text = (
        shrink_text(preamble, max(0, min(64, max_tokens // 10))) if preamble else ""
    )
    preamble_tokens = estimate_tokens(preamble_text)
    body_budget = max(0, max_tokens - heading_tokens - preamble_tokens - 4)
    if body_budget <= 0:
        return heading_text

    needs = [max(1, estimate_tokens(body)) for _, body in sections]
    floor = max(3, min(32, body_budget // max(1, len(sections) * 3)))
    base = min(floor, body_budget // len(sections))
    allocations = [base] * len(sections)
    remaining = body_budget - sum(allocations)
    if remaining > 0:
        extra_need = [max(0, need - base) for need in needs]
        total_extra = sum(extra_need)
        if total_extra:
            for i, need in enumerate(extra_need):
                allocations[i] += int(remaining * need / total_extra)
        leftover = body_budget - sum(allocations)
        if leftover > 0:
            allocations[max(range(len(needs)), key=needs.__getitem__)] += leftover

    parts: list[str] = []
    if preamble_text:
        parts.append(preamble_text)
    for (name, body), budget in zip(sections, allocations):
        clipped = _shrink_section_text(body, budget)
        parts.append(f"## {name}\n{clipped}".rstrip())
    return "\n\n".join(parts)


def build_context(
    *,
    workdir: Path,
    cfg: SparkConfig,
    history: list[ChatMessage],
    memory_block: str | None = None,
    rehydrate_block: str | None = None,
    tool_tokens: int = 0,
    _compactor=None,
) -> ContextBuild:
    """Build the exact request and its budget ledger.

    Priority: system → current turn → summary → project → memory → older
    history. The current user turn and everything after it are pinned; older
    units are evicted newest-first, preserving assistant/tool call pairs.
    """
    budget = ContextBudget.from_cfg(cfg, tool_tokens)
    system = system_prompt(workdir, cfg)
    system_tokens = estimate_message_tokens(ChatMessage(role="system", content=system))

    rest = [m for m in history if m.role != "system"]
    summaries = [m for m in rest if m.role == "summary"]
    conversation = [m for m in rest if m.role != "summary"]
    last_user = max(
        (i for i, m in enumerate(conversation) if m.role == "user"), default=-1
    )
    if last_user >= 0:
        older, current = conversation[:last_user], conversation[last_user:]
    else:
        older, current = conversation, []

    tool_cap = max(128, int(budget.usable * 0.08))
    # Parallel rounds can return many results at once. Keep the current turn's
    # tool payloads within 35% of usable and older ones within 20%, so the
    # per-result cap cannot multiply into an unbounded wedge.
    current, current_clipped = _shrink_tool_messages(
        current, tool_cap, total_cap=max(256, int(budget.usable * 0.35))
    )
    older, older_clipped = _shrink_tool_messages(
        older, tool_cap, total_cap=max(128, int(budget.usable * 0.20))
    )
    current_tokens = sum(estimate_message_tokens(m) for m in current)
    available = max(0, budget.input_limit - system_tokens - current_tokens)

    agents = "" if getattr(cfg.agent, "chat_only", False) else (load_agents_md(workdir, cfg) or "")
    project_tokens = 0
    project_text = ""
    project_message: ChatMessage | None = None
    if agents:
        project_limit = max(0, int(available * 0.25))
        project_text = shrink_text(agents, project_limit) if project_limit else ""
        if project_text:
            project_message = ChatMessage(
                role="user",
                content=f"<project_instructions>\n{project_text}\n</project_instructions>",
            )
            project_tokens = estimate_message_tokens(project_message)

    memory_text = ""
    memory_tokens = 0
    if memory_block:
        memory_limit = max(0, int(available * 0.12))
        memory_text = shrink_text(memory_block, memory_limit) if memory_limit else ""
        memory_tokens = (
            estimate_message_tokens(ChatMessage(role="user", content=memory_text))
            if memory_text
            else 0
        )

    rehydrate_text = ""
    rehydrate_tokens = 0
    rehydrate_limit = int(available * 0.15) if rehydrate_block else 0
    if rehydrate_block and rehydrate_limit >= 256:
        rehydrate_text = shrink_text(
            rehydrate_block,
            min(15000, rehydrate_limit),
            marker="\n…[post-compact files clipped]…\n",
        )
        rehydrate_tokens = (
            estimate_message_tokens(ChatMessage(role="user", content=rehydrate_text))
            if rehydrate_text
            else 0
        )

    summary_texts: list[ChatMessage] = []
    summary_tokens = 0
    if summaries:
        # A compact summary is the point of compaction: keep at least a small
        # slice even when a tiny test/default window leaves no room elsewhere.
        summary_limit = max(64, int(available * 0.20))
        per_message = max(1, summary_limit // len(summaries))
        for msg in summaries:
            text = (
                shrink_structured_summary(msg.content or "", per_message)
                if per_message
                else ""
            )
            if text:
                summary_texts.append(msg.model_copy(update={"content": text}))
                summary_tokens += estimate_message_tokens(
                    ChatMessage(role="summary", content=text)
                )

    history_limit = max(
        0, available - project_tokens - memory_tokens - summary_tokens - rehydrate_tokens
    )
    units, orphans = _units(older)
    kept_units: list[list[ChatMessage]] = []
    used_history = 0
    for unit in reversed(units):
        unit_tokens = sum(estimate_message_tokens(m) for m in unit)
        if used_history + unit_tokens > history_limit:
            break
        kept_units.append(unit)
        used_history += unit_tokens
    kept = [m for unit in reversed(kept_units) for m in unit]
    kept = _collapse_old_images(kept + current)

    out: list[ChatMessage] = [ChatMessage(role="system", content=system)]
    if project_message is not None:
        out.append(project_message)
    if memory_text:
        out.append(ChatMessage(role="user", content=memory_text))
    out.extend(summary_texts)
    if rehydrate_text:
        out.append(ChatMessage(role="user", content=rehydrate_text))
    out.extend(kept)

    history_dropped = len(older) - sum(len(u) for u in kept_units)
    history_segment = ContextSegment(
        "history", used_history, history_limit, dropped=history_dropped
    )
    segments = [
        ContextSegment("system", system_tokens, system_tokens),
        ContextSegment("project", project_tokens, int(available * 0.25)),
        ContextSegment("memory", memory_tokens, int(available * 0.12)),
        ContextSegment("summary", summary_tokens, int(available * 0.20)),
        ContextSegment(
            "rehydrate",
            rehydrate_tokens,
            min(15000, rehydrate_limit) if rehydrate_limit else 0,
        ),
        history_segment,
        ContextSegment("current", current_tokens, budget.input_limit),
        ContextSegment("tools", budget.tool_tokens, budget.tool_tokens),
    ]
    dropped: list[str] = []
    if history_segment.dropped:
        dropped.append(f"older history: {history_segment.dropped} messages")
    if orphans:
        dropped.append(f"orphan tool rows: {len(orphans)}")
    if agents and not project_text:
        dropped.append("project instructions: over budget")
    elif agents and project_text != agents:
        dropped.append("project instructions: clipped")
    if memory_block and not memory_text:
        dropped.append("memory block: over budget")
    elif memory_block and memory_text != memory_block:
        dropped.append("memory block: clipped")
    if summaries and not summary_texts:
        dropped.append("summaries: over budget")
    elif summaries and sum(
        len((text.content or "")) for text in summary_texts
    ) < sum(len((msg.content or "")) for msg in summaries):
        dropped.append("summaries: clipped")
    if rehydrate_block and not rehydrate_text:
        dropped.append("post-compact files: over budget")
    elif rehydrate_block and rehydrate_text != rehydrate_block:
        dropped.append("post-compact files: clipped")
    if current_clipped + older_clipped:
        dropped.append(f"tool outputs: {current_clipped + older_clipped} clipped")

    # Count the final messages (image collapse can change placeholders) instead
    # of summing pre-selection estimates.
    used = sum(estimate_message_tokens(m) for m in out) + budget.tool_tokens
    return ContextBuild(
        messages=out,
        budget=budget,
        segments=segments,
        dropped=dropped,
        used=used,
        overflow=used > budget.usable,
    )


def build_messages(
    *,
    workdir: Path,
    cfg: SparkConfig,
    history: list[ChatMessage],
    memory_block: str | None = None,
    rehydrate_block: str | None = None,
    _compactor=None,
) -> list[ChatMessage]:
    """Compatibility wrapper: callers that only need the request use this."""
    return build_context(
        workdir=workdir,
        cfg=cfg,
        history=history,
        memory_block=memory_block,
        rehydrate_block=rehydrate_block,
        _compactor=_compactor,
    ).messages


def _collapse_old_images(kept: list[ChatMessage]) -> list[ChatMessage]:
    """Keep images only on the newest image message; older ones become text placeholders to save tokens."""
    last = -1
    for i, m in enumerate(kept):
        if m.images:
            last = i
    out: list[ChatMessage] = []
    for i, m in enumerate(kept):
        if m.images and i != last:
            out.append(
                ChatMessage(
                    role=m.role,
                    content=f"[image attached earlier]\n{m.content or ''}",
                    tool_calls=m.tool_calls,
                    tool_call_id=m.tool_call_id,
                    name=m.name,
                )
            )
        else:
            out.append(m)
    return out


def history_token_usage(
    *,
    cfg: SparkConfig,
    history: list[ChatMessage],
    workdir: Path,
    tool_overhead_tokens: int = 0,
) -> dict:
    """Estimate total request size: system + agents.md + memory slot + history + tool schemas."""
    system = system_prompt(workdir, cfg)
    total = estimate_message_tokens(ChatMessage(role="system", content=system))
    agents: str = "" if getattr(cfg.agent, "chat_only", False) else (load_agents_md(workdir, cfg) or "")
    if agents:
        total += estimate_message_tokens(ChatMessage(role="user", content=agents))
    total += 512  # memory block slot
    total += sum(estimate_message_tokens(m) for m in history if m.role != "system")
    total += tool_overhead_tokens
    limit = effective_context_limit(cfg)
    return {
        "used": total,
        "limit": limit,
        "percent": round(total * 100 / max(1, limit), 1),
    }
