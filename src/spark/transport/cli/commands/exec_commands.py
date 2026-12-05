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



@app.command("exec", help="非交互执行单条 prompt，通过 stdout 输出最终结果（适合脚本与管道）")
def exec_cmd(
    prompt: str = typer.Argument(...),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    approval: str | None = typer.Option(None, "--approval"),
    model: str | None = typer.Option(None, "--model"),
    provider: str | None = typer.Option(None, "--provider"),
    config: Path | None = typer.Option(None, "--config"),
    sandbox_mode: str | None = typer.Option(
        None,
        "--sandbox-mode",
        help="sandbox-only | workspace | full-access | unrestricted",
    ),
    as_json: bool = typer.Option(
        False,
        "--json",
        help="输出 NDJSON 事件流（每行一个 JSON 对象，最后一行为 {\"type\":\"final\"}）；错误行 type=turn_error",
    ),
) -> None:
    try:
        workdir = workdir.resolve()
        cfg = _common_cfg(
            workdir, config, approval, model, provider, sandbox_mode=sandbox_mode
        )
        if cfg.agent.approval == "suggest":
            raise ConfigError(
                "spark exec cannot collect approvals; use --approval auto-edit or full-auto"
            )
        store = _store()
        session_id = store.create_session(
            workdir, cfg.provider.model, title=prompt[:80]
        )
        asyncio.run(_exec_async(prompt, workdir, cfg, store, session_id, as_json=as_json))
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc



def _turn_error_text(event) -> str:
    """Include the structured hint in CLI stderr, not just the title."""
    data = event.data or {}
    error = data.get("error") if isinstance(data, dict) else None
    hint = error.get("hint") if isinstance(error, dict) else None
    return f"{event.text}\n{hint}" if event.text and hint else (event.text or "")

def _echo_json(payload: dict) -> None:
    import json as _json

    typer.echo(_json.dumps(payload, ensure_ascii=False))


async def _run_test_mode(loop, sandbox, slash, as_json: bool) -> None:
    """``spark exec /test [目录]``：失败时把 traceback 回灌进 loop。"""
    from spark.slash import handle_test

    result = await asyncio.to_thread(handle_test, sandbox, slash.args)
    if as_json:
        _echo_json({"type": "test", "ok": bool(result.ok), "summary": result.summary})
    else:
        typer.echo(result.summary)
        if result.output:
            typer.echo(result.output)
    if result.ok or not result.feedback:
        raise typer.Exit(0)
    final = ""
    async for event in loop.iter_turn(result.feedback):
        if as_json:
            _echo_json(event.model_dump(mode="json", exclude_none=True))
        if event.type == "turn_end" and event.text:
            final = event.text
        if event.type == "turn_error" and event.text:
            if as_json:
                _echo_json({"type": "turn_error", "text": event.text})
            else:
                typer.echo(_turn_error_text(event), err=True)
            raise typer.Exit(1)
    if final:
        if as_json:
            _echo_json({"type": "final", "text": final})
        else:
            typer.echo(final)
    raise typer.Exit(1)


async def _run_compact_mode(loop, slash, as_json: bool) -> None:
    """``spark exec /compact [focus]``：手动压缩旧历史。"""
    compacted = await loop._maybe_compact(
        force=True, focus=slash.args, trigger="manual"
    )
    if as_json:
        _echo_json({"type": "compaction", "data": compacted})
    elif compacted:
        focus = (slash.args or "").strip()
        typer.echo(
            f"已压缩上下文：{compacted['before_tokens']} → "
            f"{compacted['after_tokens']} tokens，摘要 "
            f"{compacted['summarized_messages']} 条消息"
            + (f"；保留重点：{focus}" if focus else "")
        )
    else:
        typer.echo("当前没有可压缩的历史，或压缩未产生摘要。")
    raise typer.Exit(0)


async def _run_json_turn(loop, prompt: str) -> None:
    final = ""
    async for event in loop.iter_turn(prompt):
        _echo_json(event.model_dump(mode="json", exclude_none=True))
        if event.type == "turn_end" and event.text:
            final = event.text
        if event.type == "turn_error" and event.text:
            _echo_json({"type": "turn_error", "text": event.text})
            raise typer.Exit(1)
    _echo_json({"type": "final", "text": final})


async def _run_text_turn(loop, prompt: str) -> None:
    events = await loop.run(prompt)
    final = ""
    for event in events:
        if event.type == "turn_end" and event.text:
            final = event.text
        if event.type == "turn_error" and event.text:
            typer.echo(_turn_error_text(event), err=True)
            raise typer.Exit(1)
    typer.echo(final)


async def _exc_turn(loop, prompt: str, as_json: bool) -> None:
    if as_json:
        await _run_json_turn(loop, prompt)
    else:
        await _run_text_turn(loop, prompt)


async def _exec_async(
    prompt: str,
    workdir: Path,
    cfg: SparkConfig,
    store: SessionStore,
    session_id: str,
    *,
    as_json: bool = False,
) -> None:
    from spark.providers.factory import create_provider

    prov = create_provider(cfg)
    sandbox = _workdir_sandbox(workdir, cfg)
    from spark.tools.registry import ToolContext, ToolRegistry

    tool_ctx = ToolContext(sandbox=sandbox, config=cfg)
    registry = ToolRegistry(tool_ctx)
    bridge = await _boot_mcp(cfg, registry)
    tool_ctx.mcp_call = bridge.call
    tool_ctx.mcp_bridge = bridge
    bridge.set_sampling_handler(prov)
    from spark.tools import goal as goal_tools

    goal_tools.attach_bridges(store, lambda: session_id)
    # One-shot CLI: the process *is* the turn, so there is nothing to resume
    # after a crash. The default in-memory saver still backs in-process
    # approval interrupts without paying for a durable DB.
    loop = _agent_loop()(
        workdir=workdir,
        cfg=cfg,
        provider=prov,
        registry=registry,
        store=store,
        session_id=session_id,
        approver=None,
    )
    try:
        from spark.slash import expand_command, parse_slash

        slash = parse_slash(prompt)
        if slash is not None and slash.name == "test":
            await _run_test_mode(loop, sandbox, slash, as_json)
            return
        if slash is not None and slash.name == "compact":
            await _run_compact_mode(loop, slash, as_json)
            return
        # H5：自定义命令展开（.spark/commands/*.md）
        try:
            expanded = expand_command(str(workdir), prompt)
        except Exception:
            expanded = None
        await _exc_turn(loop, expanded or prompt, as_json)
    finally:
        await bridge.close()
        store.close()

