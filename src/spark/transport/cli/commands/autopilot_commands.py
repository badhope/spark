"""CLI commands moved out of the monolithic cli module (behaviour unchanged)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from spark.config import SparkConfig
    from spark.store import SessionStore

import typer

from spark.cli import app
from spark.errors import ConfigError, SparkError


def _make_proxy(name: str):
    def proxy(*args, **kwargs):
        import spark.cli as cli

        return getattr(cli, name)(*args, **kwargs)

    proxy.__name__ = name
    return proxy


ensure_home = _make_proxy("ensure_home")
write_config_template = _make_proxy("write_config_template")
default_home = _make_proxy("default_home")
load_config = _make_proxy("load_config")
require_api_key = _make_proxy("require_api_key")
friendly_config_error = _make_proxy("friendly_config_error")
read_config = _make_proxy("read_config")
activate_model_profile = _make_proxy("activate_model_profile")
save_config = _make_proxy("save_config")
banner = _make_proxy("banner")
ensure_skeleton = _make_proxy("ensure_skeleton")
apply_setup = _make_proxy("apply_setup")
save = _make_proxy("save")
env_api_key = _make_proxy("env_api_key")
check_health = _make_proxy("check_health")
render_health = _make_proxy("render_health")
health_exit_code = _make_proxy("health_exit_code")
config_as_dict = _make_proxy("config_as_dict")
render_config_text = _make_proxy("render_config_text")
set_value = _make_proxy("set_value")
_common_cfg = _make_proxy("_common_cfg")
_store = _make_proxy("_store")
_resolve_session = _make_proxy("_resolve_session")
_resolve_app_workdir = _make_proxy("_resolve_app_workdir")
_launch_tui = _make_proxy("_launch_tui")
is_native_provider = _make_proxy("is_native_provider")
probe_provider = _make_proxy("probe_provider")
_boot_mcp = _make_proxy("_boot_mcp")
_agent_loop = _make_proxy("_agent_loop")

def _runtime_route():
    import spark.cli as cli

    return cli._RUNTIME_ROUTE


def _workdir_sandbox(workdir: Path, cfg):
    from spark.sandbox import WorkdirSandbox

    return WorkdirSandbox(workdir, cfg)





def _installed_version() -> str:
    """Resolve the distribution version once, shared by --version and `version`."""
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("spark-agent")
    except PackageNotFoundError:
        from spark import __version__

        return __version__ or "development build"


def _probe_configured_endpoint(config: Path | None, workdir: Path) -> None:
    """List the configured endpoint's models and report which ones answer."""
    from spark.config import require_api_key
    from spark.providers.probe import list_models, probe_provider

    try:
        resolved = workdir.resolve()
        cfg = read_config(config, resolved)
        key = cfg.provider.api_key or require_api_key(cfg) or ""
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc

    if cfg.provider.name == "mock":
        typer.echo("当前是 mock 提供方，没有可探测的端点")
        return

    ids = asyncio.run(list_models(base_url=cfg.provider.base_url, api_key=key))
    if not ids:
        typer.echo(f"端点未返回模型列表：{cfg.provider.base_url}", err=True)
        typer.echo("检查 base_url 是否以 /v1 结尾、密钥是否有效", err=True)
        raise typer.Exit(1)

    typer.echo(f"端点：{cfg.provider.base_url}")
    typer.echo(f"{'模型':<34} {'结果':<10} 首包")
    ok_count = 0
    for mid in ids:
        result = asyncio.run(
            probe_provider(
                base_url=cfg.provider.base_url, api_key=key, model=mid, rounds=1
            )
        )
        if result.ok:
            ok_count += 1
            typer.echo(f"{mid[:34]:<34} {'可用':<10} {result.latency_ms} ms")
        else:
            reason = (result.error or "unknown")[:60].replace(chr(10), " ")
            typer.echo(f"{mid[:34]:<34} {'不可用':<10} {reason}")
    typer.echo("")
    typer.echo(f"{ok_count}/{len(ids)} 个模型可用")



def _workflow_emit(as_json: bool):
    import json as _json

    def emit(payload: dict) -> None:
        if as_json:
            typer.echo(_json.dumps(payload, ensure_ascii=False))
            return
        step = payload.get("step", "")
        kind = payload.get("type", "")
        if kind == "step_started":
            typer.echo(f"→ {step}", err=True)
        elif kind in {"step_completed", "step_failed"}:
            suffix = f": {payload.get('error', '')}" if payload.get("error") else ""
            typer.echo(f"{'✓' if kind == 'step_completed' else '✗'} {step}{suffix}", err=True)

    return emit


def _workflow_isolation(
    workdir: Path, cfg: SparkConfig, path: Path
) -> tuple[Path, dict[str, object] | None]:
    from spark.git_memory import TaskBeginArgs, task_begin

    main_sandbox = _workdir_sandbox(workdir, cfg)
    branch = "workflow-" + path.stem + "-" + __import__("time").strftime("%Y%m%d-%H%M%S")
    started = task_begin(main_sandbox, TaskBeginArgs(task=branch, path="."))
    if not started.ok:
        raise ConfigError(f"无法创建隔离 worktree: {started.payload}")
    exec_workdir = Path(str(started.payload["worktree_path"]))
    branch = str(started.payload.get("branch") or branch)
    return exec_workdir, {"branch": branch, "worktree": str(exec_workdir)}


def _workflow_initial(spec, workdir: Path, resume: Path | None, rerun: set[str] | None):
    if resume is None:
        return None
    import json as _json

    from spark.workflow import WorkflowRun, prepare_resume, rerun_steps

    state_path = resume if resume.is_absolute() else workdir / resume
    try:
        state = _json.loads(state_path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ConfigError(f"无法读取运行状态 {state_path}: {exc}") from exc
    initial = prepare_resume(WorkflowRun.from_state(spec, state))
    if rerun:
        initial = rerun_steps(initial, set(rerun))
    return initial


def _workflow_finish_isolation(
    workdir: Path, cfg: SparkConfig, isolation: dict[str, object] | None
) -> None:
    if isolation is None:
        return
    from spark.git_memory import TaskFinishArgs, task_finish

    finished = task_finish(
        _workdir_sandbox(workdir, cfg),
        TaskFinishArgs(
            worktree=str(isolation["worktree"]),
            branch=str(isolation["branch"]),
            success=True,
        ),
    )
    isolation["merge_hint"] = finished.payload.get("merge_hint", "")


def _print_workflow_result(
    spec, run, isolation: dict[str, object] | None, *, as_json: bool
) -> None:
    import json as _json

    if as_json:
        typer.echo(_json.dumps({
            "type": "workflow_end", "ok": run.ok, "paused": run.paused,
            "statuses": run.statuses, "errors": run.errors,
            "isolation": isolation,
        }, ensure_ascii=False))
        return
    state = "ok" if run.ok else ("paused" if run.paused else "failed")
    typer.echo(f"workflow {spec.name}: {state}")
    if isolation is not None:
        typer.echo(f"worktree: {isolation['worktree']} (branch {isolation['branch']})")
        typer.echo(str(isolation.get("merge_hint") or ""))
    for step in spec.steps:
        line = f"  {step.id}: {run.statuses.get(step.id, 'pending')}"
        if step.id in run.errors:
            line += f" ({run.errors[step.id]})"
        typer.echo(line)


async def _workflow_run_async(
    path: Path,
    workdir: Path,
    cfg: SparkConfig,
    store: SessionStore,
    session_id: str,
    *,
    max_parallel: int,
    as_json: bool,
    max_cost_usd: float = 0.0,
    isolate_worktree: bool = False,
    resume: Path | None = None,
    state_out: Path | None = None,
    stop_after: set[str] | None = None,
    rerun: set[str] | None = None,
) -> bool:
    import json as _json

    from spark.agents import discover_declared_agents
    from spark.providers.factory import create_provider
    from spark.tools import goal as goal_tools
    from spark.tools.registry import ToolContext, ToolRegistry
    from spark.workflow import AgentWorkflowRunner, load_workflow, run_workflow

    prov = create_provider(cfg)
    if isolate_worktree:
        exec_workdir, isolation = _workflow_isolation(workdir, cfg, path)
    else:
        exec_workdir, isolation = workdir, None
    sandbox = _workdir_sandbox(exec_workdir, cfg)
    tool_ctx = ToolContext(sandbox=sandbox, config=cfg)
    registry = ToolRegistry(tool_ctx)
    bridge = await _boot_mcp(cfg, registry)
    tool_ctx.mcp_call = bridge.call
    tool_ctx.mcp_bridge = bridge
    bridge.set_sampling_handler(prov)
    goal_tools.attach_bridges(store, lambda: session_id)
    loop = _agent_loop()(
        workdir=exec_workdir,
        cfg=cfg,
        provider=prov,
        registry=registry,
        store=store,
        session_id=session_id,
        approver=None,
    )
    agents = {agent.name: agent for agent in discover_declared_agents(exec_workdir)}
    emit = _workflow_emit(as_json)
    try:
        spec = load_workflow(path, workdir=workdir)
        initial = _workflow_initial(spec, workdir, resume, rerun)
        runner = AgentWorkflowRunner(loop, spec, agents=agents, on_event=None)
        run = await run_workflow(
            spec, runner, workdir=exec_workdir, max_parallel=max_parallel,
            initial_outputs=initial.outputs if initial else None,
            initial_statuses=initial.statuses if initial else None,
            initial_costs=initial.costs if initial else None,
            stop_after=stop_after,
            cost_limit_usd=(
                max_cost_usd or float(getattr(cfg.agent, "max_session_cost_usd", 0) or 0)
            ),
            cost_getter=lambda: runner.total_cost_usd,
            on_event=emit,
        )
        if state_out is not None:
            out_path = state_out if state_out.is_absolute() else workdir / state_out
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(
                _json.dumps(run.to_state(), ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        _workflow_finish_isolation(workdir, cfg, isolation)
        _print_workflow_result(spec, run, isolation, as_json=as_json)
        return run.ok or run.paused
    finally:
        await bridge.close()
        store.close()


def _autopilot_restore_state(workdir: Path, resume: Path, requirement: str, state_out: Path | None, as_json: bool, store):
    import json as _json

    from spark.autopilot import AutopilotState

    resume_path = resume if resume.is_absolute() else workdir / resume
    try:
        state = AutopilotState.from_dict(
            _json.loads(resume_path.read_text(encoding="utf-8"))
        )
    except (OSError, ValueError) as exc:
        raise ConfigError(f"无法读取 autopilot 状态 {resume_path}: {exc}") from exc
    if requirement.strip() and requirement.strip() != state.requirement.strip():
        raise ConfigError("--resume 的 requirement 与状态文件不一致；请省略该参数")
    if not state.session_id or not store.get_session(state.session_id):
        raise ConfigError("状态文件里的 session 已不存在，无法续跑")
    interrupted = state.prepare_resume()
    state.started_at = __import__("time").time()
    if interrupted and not as_json:
        typer.echo(
            f"[autopilot] 检测到中断轮：turn {state.turn} / {state.phase}；"
            "已标记为恢复，重试该轮而不是跳过",
            err=True,
        )
    return state, state_out or resume_path


def _autopilot_new_state(workdir: Path, requirement: str, store, cfg):
    from spark.autopilot import new_state

    if not requirement.strip():
        raise ConfigError("首次运行必须提供初始编程需求")
    session_id = store.create_session(
        workdir, cfg.provider.model, title=f"autopilot: {requirement[:60]}"
    )
    state = new_state(
        run_id=session_id,
        session_id=session_id,
        workdir=workdir,
        requirement=requirement.strip(),
    )
    return state, None


def _autopilot_emit(as_json: bool):
    import json as _json

    def emit(payload: dict) -> None:
        if as_json:
            typer.echo(_json.dumps(payload, ensure_ascii=False))
            return
        kind = payload.get("type")
        if kind == "turn_start":
            typer.echo(
                f"[autopilot] turn {payload.get('turn')} · {payload.get('phase')}",
                err=True,
            )
        elif kind == "turn_end":
            test = "PASS" if payload.get("test_ok") else "FAIL"
            typer.echo(
                f"[autopilot] turn {payload.get('turn')} done · tests {test} · "
                f"cost ${float(payload.get('cost_usd') or 0):.4f}",
                err=True,
            )
        elif kind == "run_end":
            typer.echo(
                f"[autopilot] {payload.get('status')}: {payload.get('message')}",
                err=True,
            )

    return emit


def _print_autopilot_result(result, state_path: Path, *, as_json: bool) -> None:
    import json as _json

    if as_json:
        typer.echo(
            _json.dumps(
                {
                    "type": "autopilot_result",
                    "status": result.status,
                    "turns": result.turn,
                    "test_ok": result.last_test_ok,
                    "test_command": result.last_test_command,
                    "state_path": str(state_path),
                    "cost_usd": round(result.total_cost_usd, 6),
                },
                ensure_ascii=False,
            )
        )
        return
    typer.echo(f"status: {result.status}")
    typer.echo(f"turns: {result.turn}")
    typer.echo(f"tests: {'PASS' if result.last_test_ok else 'FAIL'} · {result.last_test_command or 'no command'}")
    typer.echo(f"state: {state_path}")
    if result.last_error:
        typer.echo(f"note: {result.last_error}", err=True)


@app.command("autopilot", help="无人值守编程：需求→计划→编码→独立测试→失败回灌→复核")
def autopilot_cmd(
    requirement: str = typer.Argument(
        "",
        help="初始编程需求；配合 --resume 时可省略",
    ),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    approval: str = typer.Option(
        "full-auto",
        "--approval",
        help="无人值守只允许 full-auto；其他模式会等待人工，违反本命令语义",
    ),
    model: str | None = typer.Option(None, "--model"),
    provider: str | None = typer.Option(None, "--provider"),
    config: Path | None = typer.Option(None, "--config"),
    sandbox_mode: str = typer.Option(
        "workspace",
        "--sandbox-mode",
        help="默认 workspace；unrestricted 需显式 --allow-unrestricted",
    ),
    allow_unrestricted: bool = typer.Option(
        False,
        "--allow-unrestricted",
        help="允许 unrestricted 沙箱；仅限一次性、隔离环境",
    ),
    network: bool = typer.Option(
        False,
        "--network/--no-network",
        help="是否允许工具访问网络；默认关闭",
    ),
    max_turns: int = typer.Option(8, "--max-turns", min=1, max=50),
    turn_timeout: int = typer.Option(900, "--turn-timeout", min=30, max=7200),
    task_timeout: int = typer.Option(3600, "--task-timeout", min=60, max=86400),
    test_timeout: int = typer.Option(1800, "--test-timeout", min=30, max=7200),
    heartbeat_interval: int = typer.Option(
        30,
        "--heartbeat-interval",
        min=5,
        max=300,
        help="长轮次期间状态心跳写入间隔（秒）",
    ),
    max_cost_usd: float = typer.Option(
        0.0, "--max-cost-usd", min=0.0,
        help="单次运行成本上限（USD，0 = 使用 config.agent.max_session_cost_usd）",
    ),
    resume: Path | None = typer.Option(
        None, "--resume", help="从 autopilot 状态 JSON 继续",
    ),
    state_out: Path | None = typer.Option(
        None, "--state-out", help="状态文件路径；默认 .spark/autopilot/<run-id>.json",
    ),
    as_json: bool = typer.Option(False, "--json", help="输出 NDJSON 运行事件"),
) -> None:
    """Run the autonomous coding state machine against a real repository."""
    from spark.autopilot import (
        AutopilotLimits,
        AutopilotRunner,
        make_agent_turn_runner,
        make_git_diff_probe,
        make_test_verifier,
    )
    from spark.providers.factory import create_provider
    from spark.tools import goal as goal_tools
    from spark.tools.registry import ToolContext, ToolRegistry

    if approval != "full-auto":
        typer.echo(
            "spark autopilot 只在 full-auto 下运行；需要人工审批请用 spark exec / spark web",
            err=True,
        )
        raise typer.Exit(2)
    if sandbox_mode == "unrestricted" and not allow_unrestricted:
        typer.echo(
            "拒绝 unrestricted 沙箱：请显式 --allow-unrestricted 并确认是隔离环境",
            err=True,
        )
        raise typer.Exit(2)
    try:
        workdir = workdir.resolve()
        cfg = _common_cfg(
            workdir, config, approval, model, provider, sandbox_mode=sandbox_mode
        )
        cfg.agent.network_access = bool(network)
        store = _store()

        state_path = state_out
        if state_path is not None:
            state_path = state_path if state_path.is_absolute() else workdir / state_path
        if resume is not None:
            state, state_path = _autopilot_restore_state(
                workdir, resume, requirement, state_path, as_json, store
            )
        else:
            state, _ = _autopilot_new_state(workdir, requirement, store, cfg)
        limits = AutopilotLimits(
            max_turns=max_turns,
            turn_timeout_sec=turn_timeout,
            task_timeout_sec=task_timeout,
            max_cost_usd=max_cost_usd or float(cfg.agent.max_session_cost_usd or 0),
            heartbeat_interval_sec=heartbeat_interval,
        )
        if state_path is None:
            state_path = workdir / ".spark" / "autopilot" / f"{state.run_id}.json"

        prov = create_provider(cfg)
        sandbox = _workdir_sandbox(workdir, cfg)
        tool_ctx = ToolContext(sandbox=sandbox, config=cfg)
        registry = ToolRegistry(tool_ctx)
        bridge = asyncio.run(_boot_mcp(cfg, registry))
        tool_ctx.mcp_call = bridge.call
        tool_ctx.mcp_bridge = bridge
        bridge.set_sampling_handler(prov)
        goal_tools.attach_bridges(store, lambda: state.session_id)

        loop = _agent_loop()(
            workdir=workdir,
            cfg=cfg,
            provider=prov,
            registry=registry,
            store=store,
            session_id=state.session_id,
            approver=None,
        )

        emit = _autopilot_emit(as_json)
        runner = AutopilotRunner(
            state,
            turn_runner=make_agent_turn_runner(loop, timeout_sec=turn_timeout),
            verifier=make_test_verifier(sandbox, timeout_sec=test_timeout),
            diff_probe=make_git_diff_probe(workdir),
            limits=limits,
            state_path=state_path,
            on_event=emit,
        )
        try:
            result = runner.run()
        finally:
            try:
                asyncio.run(bridge.close())
            except Exception:
                pass
            store.close()

        _print_autopilot_result(result, state_path, as_json=as_json)
        if result.status != "passed":
            raise typer.Exit(1)
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


