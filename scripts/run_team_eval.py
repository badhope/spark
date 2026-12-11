#!/usr/bin/env python3
"""Run one real Agent Teams coding eval and record an auditable report.

The fixture is copied to a throwaway git workdir and two declared agents are
injected under ``.claude/agents``.  The lead is explicitly required to call the
``team`` tool; a run that never calls it is a failed sample, not a hidden
fallback to ``task``.  The report uses the team ledger/events for team metrics
and reruns the fixture test independently.
"""
from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[1]
AGENTS = {
    "implementer": '''---
name: implementer
description: Implements the requested repository change and runs focused tests.
---
你是实现专家。只改任务要求的源文件；不要修改已有测试来掩盖失败；任务明确要求补回归测试时可以新增测试文件。先读仓库，再做最小必要改动；完成后运行测试并把真实结果写进摘要。最终按“完成项 / 改动文件 / 验证 / 阻塞”四段回复。''',
    "verifier": '''---
name: verifier
description: Independently verifies the implementer's change without editing files.
---
你是独立验收专家。不要修改任何文件；读取实现者摘要和仓库 diff，运行完整测试，检查测试文件是否被改动。最终按“通过/失败 / 关键证据 / 失败原因 / 阻塞”四段回复。''',
}


def _git(workdir: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args], cwd=workdir, capture_output=True, text=True, timeout=30
    )
    return (proc.stdout or "") + (proc.stderr or "")


def prepare_workdir(fixture: Path, workdir: Path) -> None:
    if workdir.exists():
        shutil.rmtree(workdir)
    shutil.copytree(fixture, workdir)
    for cache in workdir.rglob("__pycache__"):
        shutil.rmtree(cache, ignore_errors=True)
    agents_dir = workdir / ".claude" / "agents"
    agents_dir.mkdir(parents=True, exist_ok=True)
    for name, text in AGENTS.items():
        (agents_dir / f"{name}.md").write_text(text + "\n", encoding="utf-8")
    _git(workdir, "init", "-q")
    _git(workdir, "config", "user.email", "team-eval@example.test")
    _git(workdir, "config", "user.name", "Team Eval")
    _git(workdir, "add", ".")
    _git(workdir, "commit", "-qm", "baseline")


def changed_files(workdir: Path) -> list[str]:
    tracked = _git(workdir, "diff", "--name-only", "HEAD").splitlines()
    untracked = _git(workdir, "ls-files", "--others", "--exclude-standard").splitlines()
    names = {
        line.strip()
        for line in [*tracked, *untracked]
        if line.strip()
        and not line.startswith(".spark/")
        and "__pycache__" not in line
        and ".pytest_cache" not in line
        and ".mypy_cache" not in line
        and ".ruff_cache" not in line
    }
    return sorted(names)


def parse_events(ndjson: str) -> dict[str, Any]:
    """Extract team/tool/usage facts from a real ``spark exec --json`` stream."""
    events: list[dict[str, Any]] = []
    for line in ndjson.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if isinstance(event, dict):
            events.append(event)
    team_start = next((e for e in events if e.get("type") == "team_start"), None)
    team_end = next((e for e in events if e.get("type") == "team_end"), None)
    turn_end = next((e for e in reversed(events) if e.get("type") == "turn_end"), None)
    tool_ids = {
        str((e.get("tool_call") or {}).get("id"))
        for e in events
        if e.get("type") == "tool_start" and isinstance(e.get("tool_call"), dict)
    }
    tool_ids.discard("None")
    errors = [
        str(e.get("text") or "")
        for e in events
        if e.get("type") == "turn_error" and e.get("text")
    ]
    team_data = team_end.get("data") if isinstance(team_end, dict) else {}
    team_data = team_data if isinstance(team_data, dict) else {}
    turn_data = turn_end.get("data") if isinstance(turn_end, dict) else {}
    turn_data = turn_data if isinstance(turn_data, dict) else {}
    members_ok = bool(team_data.get("members")) and all(
        bool(m.get("ok")) for m in team_data.get("members", []) if isinstance(m, dict)
    )
    return {
        "events": len(events),
        "team_called": team_start is not None and team_end is not None,
        "team_id": team_data.get("team_id"),
        "team_mode": team_data.get("mode"),
        "team_members": team_data.get("members") or [],
        "members_ok": members_ok,
        "team_errors": team_data.get("errors") or [],
        "team_usage": team_data.get("usage") or turn_data.get("usage") or {},
        "tool_calls": len(tool_ids),
        "turn_errors": errors,
        "final": next(
            (str(e.get("text") or "") for e in reversed(events) if e.get("type") == "final"),
            "",
        ),
    }


def build_prompt(task_prompt: str, mode: str) -> str:
    if mode == "parallel":
        return f'''<repo_task>
{task_prompt}
</repo_task>

这是团队评测任务，不是单人任务。你必须调用 `team` 工具且只调用一次；不要用 `task` 工具替代它。
mode 固定为 `parallel`。
members 必须是两个 `implementer`，每人一个互不依赖的文件范围；不要放 verifier 到并行团队里假装验收：
1. `implementer`：只改任务指定的第一块文件，运行该块的测试。
2. `implementer`：只改任务指定的第二块文件，运行该块的测试。
shared_context 写明“两名成员只改各自文件；不要修改已有测试；不要替对方改文件；最终由 lead 运行完整 pytest 并复核两边结果”。
团队完成后，由你运行完整 pytest；如果失败，继续修复，不要谎报通过。'''
    return f'''<repo_task>
{task_prompt}
</repo_task>

这是团队评测任务，不是单人任务。你必须调用 `team` 工具且只调用一次；不要用 `task` 工具替代它。
mode 固定为 `{mode}`。
members 必须是两个已声明的角色：
1. `implementer`：读仓库、实现任务、运行针对性测试；不要改测试文件。
2. `verifier`：独立读取 diff 并运行完整 pytest；不要修改任何文件。
shared_context 写明“不要修改已有测试来掩盖失败；任务要求补回归测试时允许新增 tests/；最终以独立 pytest 结果为准”。
团队完成后，由你检查 verifier 的结果；如果测试失败，继续修复，不要谎报通过。'''


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--fixture", required=True, help="directory containing task.json")
    parser.add_argument("--config", required=True, help="Spark TOML config with a real model")
    parser.add_argument("--mode", choices=["parallel", "sequential"], default="sequential")
    parser.add_argument("--workdir", default="", help="throwaway workdir")
    parser.add_argument("--out-dir", default="", help="directory for ndjson/report")
    parser.add_argument("--task-timeout", type=int, default=900)
    parser.add_argument(
        "--allow-test-changes",
        action="store_true",
        help="permit added regression tests when the task explicitly asks for them",
    )
    parser.add_argument("--test-timeout", type=int, default=120)
    parser.add_argument("--keep-workdir", action="store_true")
    args = parser.parse_args()

    fixture = Path(args.fixture).resolve()
    meta = json.loads((fixture / "task.json").read_text(encoding="utf-8"))
    task_id = str(meta["id"])
    test_command = str(meta.get("test_command") or "python -m pytest -q")
    run_slug = f"{task_id}-{args.mode}"
    workdir = Path(args.workdir or f"/tmp/spark-team-eval-{run_slug}").resolve()
    out_dir = Path(args.out_dir or REPO / "docs" / "mvp" / "artifacts" / "team-eval" / run_slug).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    prepare_workdir(fixture, workdir)

    prompt = build_prompt(str(meta["prompt"]), args.mode)
    env = {
        "PYTHONPATH": str(REPO / "src"),
        "PATH": "/usr/local/bin:/usr/bin:/bin",
        "HOME": str(Path.home()),
    }
    cmd = [
        sys.executable, "-m", "spark", "exec", prompt,
        "--workdir", str(workdir),
        "--config", args.config,
        "--approval", "full-auto",
        "--sandbox-mode", "workspace",
        "--json",
    ]
    started = time.monotonic()
    timed_out = False
    try:
        proc = subprocess.run(
            cmd, cwd=workdir, env=env, capture_output=True, text=True,
            timeout=args.task_timeout,
        )
        stdout, stderr, code = proc.stdout, proc.stderr, proc.returncode
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        stdout = exc.stdout.decode() if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode() if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        code = 124
    elapsed = round(time.monotonic() - started, 1)
    (out_dir / "run.ndjson").write_text(stdout, encoding="utf-8")
    (out_dir / "stderr.log").write_text(stderr, encoding="utf-8")
    parsed = parse_events(stdout)
    changed = changed_files(workdir)
    tests_changed = [p for p in changed if p == "tests" or p.startswith("tests/")]
    test = subprocess.run(
        test_command, shell=True, cwd=workdir, capture_output=True, text=True,
        timeout=args.test_timeout + 30,
    ) if not timed_out else None
    team_members = parsed["team_members"]
    members_ok = parsed["members_ok"]
    passed = (
        bool(parsed["team_called"])
        and members_ok
        and not timed_out
        and code == 0
        and test is not None
        and test.returncode == 0
        and (args.allow_test_changes or not tests_changed)
    )
    status = "passed" if passed else ("timeout" if timed_out else ("team_not_used" if not parsed["team_called"] else "failed"))
    report = {
        "task": task_id,
        "fixture": str(fixture),
        "workdir": str(workdir),
        "model_config": args.config,
        "mode": args.mode,
        "status": status,
        "passed": passed,
        "team_called": parsed["team_called"],
        "team_id": parsed["team_id"],
        "team_mode": parsed["team_mode"],
        "team_members": team_members,
        "team_errors": parsed["team_errors"],
        "members_ok": members_ok,
        "tool_calls": parsed["tool_calls"],
        "changed_files": changed,
        "changed_file_count": len(changed),
        "tests_changed": tests_changed,
        "tests_changed_allowed": bool(args.allow_test_changes),
        "seconds": elapsed,
        "exit_code": code,
        "test_command": test_command,
        "final_test_exit": test.returncode if test is not None else None,
        "team_usage": parsed["team_usage"],
        "turn_errors": parsed["turn_errors"],
        "final_preview": parsed["final"][:500],
        "ndjson_path": str(out_dir / "run.ndjson"),
    }
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False))
    if not args.keep_workdir:
        shutil.rmtree(workdir, ignore_errors=True)
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
