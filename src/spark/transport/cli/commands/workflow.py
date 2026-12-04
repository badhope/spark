"""CLI command group: multi-agent YAML workflows."""

from __future__ import annotations

import asyncio
from pathlib import Path

import typer

from spark.errors import ConfigError, SparkError


def _common_cfg(*args, **kwargs):
    from spark.cli import _common_cfg as cli_common_cfg

    return cli_common_cfg(*args, **kwargs)


def _store():
    from spark.cli import _store as cli_store

    return cli_store()


def _workflow_run_async(*args, **kwargs):
    from spark.cli import _workflow_run_async as run

    return run(*args, **kwargs)


workflow_app = typer.Typer(help="多 Agent YAML 工作流：校验 DAG / 输出执行图")

workflow_app = typer.Typer(help="多 Agent YAML 工作流：校验 DAG / 输出执行图")


@workflow_app.command("validate", help="校验工作流角色、步骤和依赖环")
def workflow_validate_cmd(
    path: Path = typer.Argument(..., help="YAML 工作流文件"),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    check_agents: bool = typer.Option(False, "--check-agents", help="校验 role.agent 是否存在于 .claude/agents"),
) -> None:
    from spark.workflow import load_workflow

    agents = None
    if check_agents:
        from spark.agents import discover_declared_agents

        agents = {agent.name for agent in discover_declared_agents(workdir.resolve())}
    try:
        spec = load_workflow(path, workdir=workdir, available_agents=agents)
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(f"✓ {spec.name} v{spec.version}: {len(spec.roles)} roles, {len(spec.steps)} steps")
    typer.echo("order: " + " -> ".join(spec.order()))


@workflow_app.command("graph", help="输出工作流执行图 JSON")
def workflow_graph_cmd(
    path: Path = typer.Argument(...),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    pretty: bool = typer.Option(True, "--pretty/--compact"),
) -> None:
    import json

    from spark.workflow import load_workflow

    try:
        spec = load_workflow(path, workdir=workdir)
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(json.dumps(spec.graph(), ensure_ascii=False, indent=2 if pretty else None))


@workflow_app.command("run", help="按 DAG 并发执行 YAML 工作流")
def workflow_run_cmd(
    path: Path = typer.Argument(..., help="YAML 工作流文件"),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    approval: str | None = typer.Option(None, "--approval"),
    model: str | None = typer.Option(None, "--model"),
    provider: str | None = typer.Option(None, "--provider"),
    config: Path | None = typer.Option(None, "--config"),
    sandbox_mode: str | None = typer.Option(None, "--sandbox-mode"),
    max_parallel: int = typer.Option(2, "--max-parallel", min=1, max=8),
    max_cost_usd: float = typer.Option(
        0.0, "--max-cost-usd", min=0.0,
        help="工作流总成本上限（USD，0 = 使用 config.agent.max_session_cost_usd）",
    ),
    isolate_worktree: bool = typer.Option(
        False, "--isolate-worktree",
        help="在独立 Git worktree/任务分支中运行，主树零触碰",
    ),
    resume: Path | None = typer.Option(None, "--resume", help="从 state-out JSON 继续"),
    state_out: Path | None = typer.Option(
        Path(".spark/workflow-runs/latest.json"),
        "--state-out",
        help="运行结束写状态 JSON（供 Web 执行图读取）",
    ),
    stop_after: list[str] = typer.Option(None, "--stop-after", help="指定步骤完成后暂停，可重复"),
    rerun: list[str] = typer.Option(None, "--rerun", help="配合 --resume 单节点重跑，可重复"),
    as_json: bool = typer.Option(False, "--json", help="输出 NDJSON 工作流事件"),
) -> None:
    try:
        workdir = workdir.resolve()
        cfg = _common_cfg(
            workdir, config, approval, model, provider, sandbox_mode=sandbox_mode
        )
        if cfg.agent.approval == "suggest":
            raise ConfigError(
                "spark workflow run cannot collect approvals; use --approval auto-edit or full-auto"
            )
        store = _store()
        session_id = store.create_session(workdir, cfg.provider.model, title=path.name)
        if rerun and resume is None:
            raise ConfigError("--rerun 需要同时提供 --resume <state.json>")
        ok = asyncio.run(
            _workflow_run_async(
                path, workdir, cfg, store, session_id,
                max_parallel=max_parallel, as_json=as_json,
                max_cost_usd=max_cost_usd, isolate_worktree=isolate_worktree,
                resume=resume, state_out=state_out,
                stop_after=set(stop_after or ()), rerun=set(rerun or ()),
            )
        )
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc
    if not ok:
        raise typer.Exit(1)





__all__ = ["workflow_app"]
