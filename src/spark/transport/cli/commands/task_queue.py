"""CLI command: task queue management."""

from __future__ import annotations

from typing import Any

import typer


def _store():
    from spark.cli import _store as cli_store

    return cli_store()


def _queue_add(store, prompt, *, title, workdir, priority, kind, max_turns, turn_timeout, task_timeout, test_timeout, max_cost_usd, state_path) -> None:
    from pathlib import Path as _Path

    if not prompt or not prompt.strip():
        typer.echo("add 需要任务提示词", err=True)
        raise typer.Exit(1)
    kind_value = kind.strip().lower()
    if kind_value not in {"agent", "autopilot"}:
        typer.echo("--kind 只支持 agent / autopilot", err=True)
        raise typer.Exit(1)
    options: dict[str, Any] = {}
    if kind_value == "autopilot":
        options = {
            "max_turns": max_turns,
            "turn_timeout_sec": turn_timeout,
            "task_timeout_sec": task_timeout,
            "test_timeout_sec": test_timeout,
            "max_cost_usd": max_cost_usd,
        }
        raw_state = state_path.strip()
        if raw_state:
            candidate = _Path(raw_state)
            if candidate.is_absolute() or candidate.name != raw_state or not raw_state.endswith(".json"):
                typer.echo("--state-path 只能是 .json 文件名，不能带目录或绝对路径", err=True)
                raise typer.Exit(1)
            options["state_path"] = raw_state
    task = store.enqueue_agent_task(
        prompt,
        title=title,
        workdir=workdir or str(_Path.cwd()),
        priority=priority,
        kind=kind_value,
        options=options,
    )
    typer.echo(f"已入队：{task['id']}")


def _print_queue(store, as_json: bool) -> None:
    import json as _json

    data: dict[str, Any] = {
        "paused": store.queue_paused(),
        "counts": store.queue_counts(),
        "tasks": store.list_agent_tasks(),
    }
    if as_json:
        typer.echo(_json.dumps(data, ensure_ascii=False, indent=2))
        return
    typer.echo("暂停" if data["paused"] else "运行中", nl=False)
    typer.echo("  " + ", ".join(f"{k}={v}" for k, v in sorted(data["counts"].items())))
    for row in data["tasks"]:
        typer.echo(f"{row['id']}\t{row['status']}\t{row.get('title') or row['prompt'][:40]}")


def queue_cmd(
    action: str = typer.Argument("list", help="list / add / pause / resume / cancel"),
    prompt: str | None = typer.Argument(None, help="add 时的任务提示词"),
    task_id: str | None = typer.Option(None, "--id", help="cancel 时的任务 id"),
    title: str = typer.Option("", "--title", help="任务标题"),
    workdir: str = typer.Option("", "--workdir", help="任务工作目录（默认当前目录）"),
    priority: int = typer.Option(0, "--priority", help="优先级，越大越先跑"),
    kind: str = typer.Option("agent", "--kind", help="agent / autopilot"),
    max_turns: int = typer.Option(8, "--max-turns", min=1, max=50, help="autopilot 最大轮次"),
    turn_timeout: int = typer.Option(900, "--turn-timeout", min=30, max=7200),
    task_timeout: int = typer.Option(3600, "--task-timeout", min=60, max=86400),
    test_timeout: int = typer.Option(1800, "--test-timeout", min=30, max=7200),
    max_cost_usd: float = typer.Option(0.0, "--max-cost-usd", min=0.0),
    state_path: str = typer.Option(
        "",
        "--state-path",
        help="autopilot 状态文件名，只能落在 .spark/autopilot（默认 queue-<id>.json）",
    ),
    as_json: bool = typer.Option(False, "--json", help="输出 JSON"),
) -> None:
    store = _store()
    try:
        act = action.strip().lower()
        if act == "add":
            _queue_add(
                store,
                prompt,
                title=title,
                workdir=workdir,
                priority=priority,
                kind=kind,
                max_turns=max_turns,
                turn_timeout=turn_timeout,
                task_timeout=task_timeout,
                test_timeout=test_timeout,
                max_cost_usd=max_cost_usd,
                state_path=state_path,
            )
            return
        if act == "pause":
            store.set_queue_paused(True)
            typer.echo("队列已暂停")
            return
        if act == "resume":
            store.set_queue_paused(False)
            typer.echo("队列已恢复")
            return
        if act == "cancel":
            if not task_id:
                typer.echo("cancel 需要 --id", err=True)
                raise typer.Exit(1)
            if not store.cancel_agent_task(task_id):
                typer.echo("任务不存在或已在运行", err=True)
                raise typer.Exit(1)
            typer.echo(f"已取消：{task_id}")
            return
        if act != "list":
            typer.echo("action 只支持 list/add/pause/resume/cancel", err=True)
            raise typer.Exit(1)
        _print_queue(store, as_json)
    finally:
        store.close()



def register(app: typer.Typer) -> None:
    app.command("queue", help="管理空闲任务队列（入队/列出/暂停/恢复/取消）")(queue_cmd)


__all__ = ["queue_cmd", "register"]
