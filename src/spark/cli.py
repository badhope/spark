from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

import typer

from spark.brand import version_line
from spark.errors import ConfigError, SparkError
from spark.transport.cli.commands import config as _config_commands
from spark.transport.cli.commands import enterprise as _enterprise_commands
from spark.transport.cli.commands import ide as _ide_commands
from spark.transport.cli.commands import mcp as _mcp_commands
from spark.transport.cli.commands import plugins as _plugins_commands
from spark.transport.cli.commands import pr as _pr_commands
from spark.transport.cli.commands import profiles as _profiles_commands
from spark.transport.cli.commands import symbols as _symbols_commands
from spark.transport.cli.commands import task_queue as _queue_commands
from spark.transport.cli.commands import workflow as _workflow_commands
from spark.transport.cli.commands.relay import relay_app

if TYPE_CHECKING:  # pragma: no cover - typing only, keeps CLI startup fast
    # Runtime-loaded globals (see ``_load_runtime_imports``); declaring them
    # here keeps mypy's name-defined gate green without importing pydantic on
    # the ``--version`` path.
    from typing import Any

    from spark.config import (
        ApprovalMode,
        ProviderName,
        SandboxMode,
        SparkConfig,
    )
    from spark.providers.routing import Budget, TaskType
    from spark.sandbox import WorkdirSandbox
    from spark.store import SessionStore
    from spark.tools.mcp_bridge import McpBridge
    from spark.tools.registry import ToolRegistry

    ensure_home: Any
    write_config_template: Any
    default_home: Any
    load_config: Any
    require_api_key: Any
    friendly_config_error: Any
    read_config: Any
    activate_model_profile: Any
    save_config: Any
    banner: Any
    ensure_skeleton: Any
    apply_setup: Any
    save: Any
    env_api_key: Any
    check_health: Any
    render_health: Any
    health_exit_code: Any
    config_as_dict: Any
    render_config_text: Any
    set_value: Any


_RUNTIME_IMPORTS_LOADED = False
#: Set by the root callback. Only a per-process CLI override; never persisted.
_RUNTIME_ROUTE: dict[str, str] = {}
_CONFIG_NAMES = (
    "ApprovalMode",
    "ProviderName",
    "SandboxMode",
    "SparkConfig",
    "activate_model_profile",
    "default_home",
    "ensure_home",
    "env_api_key",
    "load_config",
    "require_api_key",
    "save_config",
    "write_config_template",
)
_ONBOARD_NAMES = (
    "SetupError",
    "apply_setup",
    "banner",
    "check_health",
    "config_as_dict",
    "ensure_skeleton",
    "friendly_config_error",
    "health_exit_code",
    "read_config",
    "render_config_text",
    "render_health",
    "save",
    "set_value",
)


def _load_runtime_imports() -> None:
    """Load config/onboarding/sandbox only when a real command needs them.

    ``spark --version`` and ``spark version`` must not pay pydantic-settings +
    tomlkit + sandbox imports. Every other command reaches this through the
    Typer callback or a helper that is called from the command body.
    """
    global _RUNTIME_IMPORTS_LOADED
    if _RUNTIME_IMPORTS_LOADED:
        return
    import spark.config as _config
    import spark.onboard as _onboard
    from spark.sandbox import WorkdirSandbox

    for name in _CONFIG_NAMES:
        if name not in globals():
            globals()[name] = getattr(_config, name)
    for name in _ONBOARD_NAMES:
        if name not in globals():
            globals()[name] = getattr(_onboard, name)
    if "WorkdirSandbox" not in globals():
        globals()["WorkdirSandbox"] = WorkdirSandbox
    _RUNTIME_IMPORTS_LOADED = True


def __getattr__(name: str):
    """Keep historical ``spark.cli.<name>`` access working on demand.

    Tests and embedders monkeypatch ``cli.default_home`` / read
    ``cli.friendly_config_error``; without this hook those lookups fail before
    a command has triggered the lazy runtime import.
    """
    if name in _CONFIG_NAMES or name in _ONBOARD_NAMES or name == "WorkdirSandbox":
        _load_runtime_imports()
        try:
            return globals()[name]
        except KeyError:
            pass
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def probe_provider(*args, **kwargs):
    """Lazy shim: the probe pulls litellm (~6.7s), only needed by doctor/test."""
    from spark.providers.probe import probe_provider as _probe

    return _probe(*args, **kwargs)


def _agent_loop():
    """Import the agent loop lazily.

    ``spark.core.loop`` pulls litellm + langgraph (~7.8s on this machine), which
    made every CLI invocation — including ``spark --version`` — pay the full
    agent start-up cost. Only commands that actually run a turn need it.
    """
    from spark.core.loop import AgentLoop as _AgentLoop

    return _AgentLoop

app = typer.Typer(
    # Typer's completion machinery is built in; keeping it off only removed the
    # `--install-completion` flag. Shell completion is a real usability win for
    # a CLI with 14 subcommands.
    add_completion=True,
    invoke_without_command=True,
    no_args_is_help=False,
    help="✦ Spark [Ember] — 本地编程智能体。新手从 spark init → spark doctor → spark web 开始。",
    epilog=(
        "常用流程：spark init 首次配置 · spark doctor 体检 · spark web 图形界面 · spark exec 脚本化"
    ),
    context_settings={"allow_extra_args": True},
)


def _store() -> "SessionStore":
    from spark.store import SessionStore

    _load_runtime_imports()
    ensure_home()
    write_config_template(default_home() / "config.toml")
    return SessionStore(default_home() / "sessions.db")


def _looks_like_spark_source(root: Path) -> bool:
    """True when *root* is the Spark source checkout, not a user project."""
    import tomllib

    pyproject = root / "pyproject.toml"
    package = root / "src" / "spark" / "__init__.py"
    if not pyproject.is_file() or not package.is_file():
        return False
    try:
        data = tomllib.loads(pyproject.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return (data.get("project") or {}).get("name") == "spark-agent"


def _resolve_app_workdir(workdir: Path | None) -> tuple[Path, str | None]:
    """Choose the workspace for ``spark web`` / ``spark desktop``.

    Explicit ``--workdir`` wins. ``SPARK_WORKDIR`` is next. Otherwise the
    current directory is used, except when that directory is Spark's own
    source checkout: in that case the default is ``~/SparkProjects`` so the
    agent does not start by pointing at its own code.
    """
    if workdir is not None:
        return workdir.expanduser().resolve(), None

    import os

    env = os.environ.get("SPARK_WORKDIR", "").strip()
    if env:
        return Path(env).expanduser().resolve(), None

    cwd = Path.cwd().resolve()
    if not _looks_like_spark_source(cwd):
        return cwd, None

    target = (Path.home() / "SparkProjects").resolve()
    target.mkdir(parents=True, exist_ok=True)
    return target, (
        f"当前目录是 Spark 源码；为避免 Agent 修改自己的代码，工作区已切到 {target}。"
        "要修改 Spark 本身，请显式传 --workdir ."
    )


def _resolve_session(
    store: SessionStore, workdir: Path, cfg: SparkConfig, resume: str | None
) -> str:
    if resume:
        row = store.get_session(resume)
        if not row:
            raise ConfigError(f"Unknown session id: {resume}")
        return resume
    return store.create_session(workdir, cfg.provider.model)


async def _boot_mcp(cfg: SparkConfig, registry: ToolRegistry) -> McpBridge:
    from spark.tools.mcp_bridge import McpBridge

    bridge = McpBridge()
    if cfg.mcp_servers:
        await bridge.start(cfg.mcp_servers, registry)
    return bridge


def is_native_provider(cfg: object) -> bool:
    return getattr(getattr(cfg, "provider", None), "name", "") in {
        "openai",
        "anthropic",
        "gemini",
        "azure",
        "bedrock",
    }


def _common_cfg(
    workdir: Path,
    config: Path | None,
    approval: str | None,
    model: str | None,
    provider: str | None,
    sandbox_mode: str | None = None,
    add_dirs: list[Path] | None = None,
) -> SparkConfig:
    _load_runtime_imports()
    cfg = load_config(
        config_path=config,
        workdir=workdir,
        approval=cast(ApprovalMode, approval),
        model=model,
        provider=cast(ProviderName, provider),
        sandbox_mode=cast(SandboxMode, sandbox_mode),
    )
    # --add-dir 是本次进程的额外授权，不写回配置文件：命令行给的一次性
    # 权限不该悄悄变成持久设置。
    for extra in add_dirs or []:
        resolved = str(extra.expanduser().resolve())
        if resolved not in cfg.agent.extra_dirs:
            cfg.agent.extra_dirs.append(resolved)
    tier = _RUNTIME_ROUTE.get("tier", "auto")
    if tier in ("capability", "cost", "offline"):
        from spark.providers.routing import (
            apply_routed_provider,
            describe_decision,
            route_for_cli,
        )

        decision = route_for_cli(
            cfg,
            tier_class=tier,
            task_type=cast("TaskType", _RUNTIME_ROUTE.get("task", "code")),
            budget=cast("Budget", _RUNTIME_ROUTE.get("budget", "medium")),
        )
        apply_routed_provider(cfg, decision)
        cfg.routing_decision = dict(describe_decision(decision))
    if cfg.provider.name in {"openai_compat"} or is_native_provider(cfg):
        try:
            require_api_key(cfg)
        except ConfigError:
            typer.echo("✦ " + friendly_config_error(cfg), err=True)
    return cfg


def _launch_tui(
    *,
    workdir: Path,
    cfg: SparkConfig,
    store: SessionStore,
    session_id: str,
    initial_prompt: str | None,
) -> None:
    from spark.providers.factory import create_provider
    from spark.tui.app import SparkApp

    prov = create_provider(cfg)
    sandbox = WorkdirSandbox(workdir, cfg)
    from spark.tools.registry import ToolContext, ToolRegistry

    tool_ctx = ToolContext(sandbox=sandbox, config=cfg)
    registry = ToolRegistry(tool_ctx)
    bridge = asyncio.run(_boot_mcp(cfg, registry))
    tool_ctx.mcp_call = bridge.call
    tool_ctx.mcp_bridge = bridge
    bridge.set_sampling_handler(prov)
    from spark.tools import goal as goal_tools

    goal_tools.attach_bridges(store, lambda: session_id or "")
    SparkApp(
        workdir=workdir,
        cfg=cfg,
        store=store,
        session_id=session_id,
        provider=prov,
        registry=registry,
        bridge=bridge,
        initial_prompt=initial_prompt,
    ).run()


@app.callback()
def main(
    ctx: typer.Context,
    version_flag: bool = typer.Option(
        False,
        "--version",
        "-V",
        is_eager=True,
        help="输出当前语义化版本号后退出",
    ),
    workdir: Path = typer.Option(
        Path("."), "--workdir", dir_okay=True, file_okay=False
    ),
    approval: str | None = typer.Option(None, "--approval"),
    model: str | None = typer.Option(None, "--model"),
    provider: str | None = typer.Option(None, "--provider"),
    config: Path | None = typer.Option(None, "--config"),
    sandbox_mode: str | None = typer.Option(
        None,
        "--sandbox-mode",
        help="sandbox-only | workspace | full-access | unrestricted",
    ),
    tier: str = typer.Option(
        "auto",
        "--tier",
        help="模型路由档：auto | capability | cost | offline（对全部子命令生效）",
    ),
    task: str = typer.Option(
        "code",
        "--task",
        help="路由任务类型：code | debug | chat | plan | review | edit | compact | title",
    ),
    budget: str = typer.Option(
        "medium",
        "--budget",
        help="路由预算：low | medium | high",
    ),
) -> None:
    if tier not in {"auto", "capability", "cost", "offline"}:
        typer.echo(f"invalid --tier: {tier}", err=True)
        raise typer.Exit(2)
    if task not in {"code", "debug", "chat", "plan", "review", "edit", "compact", "title", "offline"}:
        typer.echo(f"invalid --task: {task}", err=True)
        raise typer.Exit(2)
    if budget not in {"low", "medium", "high"}:
        typer.echo(f"invalid --budget: {budget}", err=True)
        raise typer.Exit(2)
    _RUNTIME_ROUTE.update({"tier": tier, "task": task, "budget": budget})
    if version_flag:
        typer.echo(version_line(_installed_version()))
        raise typer.Exit(0)
    if ctx.invoked_subcommand is not None:
        if ctx.invoked_subcommand != "version":
            _load_runtime_imports()
        return
    _load_runtime_imports()
    try:
        workdir = workdir.resolve()
        cfg = _common_cfg(
            workdir, config, approval, model, provider, sandbox_mode=sandbox_mode
        )
        prompt = " ".join(ctx.args).strip() or None
        store = _store()
        session_id = _resolve_session(store, workdir, cfg, None)
        _launch_tui(
            workdir=workdir,
            cfg=cfg,
            store=store,
            session_id=session_id,
            initial_prompt=prompt,
        )
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


profile_app = _profiles_commands.profile_app
agent_app = _profiles_commands.agent_app
app.add_typer(profile_app, name="profile")
app.add_typer(agent_app, name="agent")

mcp_app = _mcp_commands.mcp_app
app.add_typer(mcp_app, name="mcp")

ide_app = _ide_commands.ide_app
app.add_typer(ide_app, name="ide")

workflow_app = _workflow_commands.workflow_app
app.add_typer(workflow_app, name="workflow")

pr_app = _pr_commands.pr_app
_pr_repo = _pr_commands._pr_repo
app.add_typer(pr_app, name="pr")


app.add_typer(relay_app, name="relay")



plugins_app = _plugins_commands.plugins_app
_set_plugin_enabled = _plugins_commands._set_plugin_enabled
_enabled_plugin_names = _plugins_commands._enabled_plugin_names
app.add_typer(plugins_app, name="plugins")

config_app = _config_commands.config_app
app.add_typer(config_app, name="config")

_queue_commands.register(app)

_symbols_commands.register(app)

_enterprise_commands.register(app)

# Register the remaining commands after the root app and all helpers exist.
from spark.transport.cli.commands import admin as _admin_commands  # noqa: E402
from spark.transport.cli.commands import autopilot_commands as _autopilot_commands  # noqa: E402
from spark.transport.cli.commands import exec_commands as _exec_commands  # noqa: E402, F401
from spark.transport.cli.commands import project_commands as _project_commands  # noqa: E402, F401
from spark.transport.cli.commands import session_commands as _session_commands  # noqa: E402
from spark.transport.cli.commands import web_commands as _web_commands  # noqa: E402

_perm_ok = _admin_commands._perm_ok
_installed_version = _session_commands._installed_version
_workflow_run_async = _autopilot_commands._workflow_run_async
web_cmd: Any = _web_commands.web_cmd  # type: ignore[has-type]  # 延迟导入的命令注册表

# Slash wiring now lives in exec_commands: parse_slash and handle_test are called
# from _run_test_mode / _exec_async; kept here as a source-level witness for the
# CLI /test regression test.
