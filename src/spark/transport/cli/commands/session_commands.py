"""CLI commands moved out of the monolithic cli module (behaviour unchanged)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    pass

import typer

from spark.brand import version_line
from spark.cli import app
from spark.errors import SparkError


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



@app.command("sessions", help="列出所有会话，按更新时间倒序")
def sessions_cmd() -> None:
    store = _store()
    rows = store.list_sessions()
    store.close()
    if not rows:
        typer.echo("No sessions.")
        return
    for row in rows:
        typer.echo(
            f"{row['id']}\t{row['updated_at']}\t{row['workdir']}\t{row['title']}"
        )


@app.command("resume")
def resume_cmd(
    session_id: str = typer.Argument(...),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    approval: str | None = typer.Option(None, "--approval"),
    model: str | None = typer.Option(None, "--model"),
    provider: str | None = typer.Option(None, "--provider"),
    config: Path | None = typer.Option(None, "--config"),
) -> None:
    try:
        workdir = workdir.resolve()
        cfg = _common_cfg(workdir, config, approval, model, provider)
        store = _store()
        session_id = _resolve_session(store, workdir, cfg, session_id)
        row = store.get_session(session_id)
        if row:
            workdir = Path(row["workdir"])
        _launch_tui(
            workdir=workdir,
            cfg=cfg,
            store=store,
            session_id=session_id,
            initial_prompt=None,
        )
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("version", help="输出当前语义化版本号")
def version_cmd() -> None:
    """Show the installed Spark version."""
    typer.echo(version_line(_installed_version()))


def _installed_version() -> str:
    """Resolve the distribution version once, shared by --version and `version`."""
    from importlib.metadata import PackageNotFoundError, version

    try:
        return version("spark-agent")
    except PackageNotFoundError:
        from spark import __version__

        return __version__ or "development build"


@app.command("models", help="查询开放模型目录（models.dev）——搜索模型/价格/上下文长度")
def models_cmd(
    query: str = typer.Argument("", help="关键词（供应商或模型名，留空列出少量热门）"),
    limit: int = typer.Option(20, "--limit", "-n", help="最多返回条数"),
    refresh: bool = typer.Option(False, "--refresh", help="强制刷新目录缓存（默认 24h）"),
    probe: bool = typer.Option(
        False, "--probe", help="不查公共目录，改为探测当前配置的端点（列出并逐个试活）"
    ),
    config: Path | None = typer.Option(None, "--config"),
    workdir: Path = typer.Option(Path("."), "--workdir"),
) -> None:
    from spark import model_catalog
    from spark.config import default_home

    if probe:
        _probe_configured_endpoint(config, workdir)
        return

    catalog = model_catalog.fetch_catalog(default_home(), force=refresh)
    rows = model_catalog.search(catalog, query, limit=limit)
    if not rows:
        typer.echo("（无匹配结果——网络不可达时会退回内置精简目录）")
        return
    typer.echo(f"{'供应商':<16} {'模型':<34} {'上下文':<10} 价格(USD/1M in/out)")
    for r in rows:
        cost = r.get("cost") or {}
        ctx = r.get("context")
        ctx_s = f"{ctx // 1000}k" if isinstance(ctx, int) else "-"
        try:
            price_s = f"{float(cost.get('input') or 0):g} / {float(cost.get('output') or 0):g}"
        except (TypeError, ValueError):
            price_s = "-"
        typer.echo(f"{r['provider'][:16]:<16} {r['model'][:34]:<34} {ctx_s:<10} {price_s}")


def _probe_configured_endpoint(config: Path | None, workdir: Path) -> None:
    """List the configured endpoint's models and report which ones answer.

    `spark models` alone reads a public catalogue, which says nothing about
    whether *your* key can serve a given model — the failure mode this project
    hit repeatedly (listed but 404, or listed but out of quota).
    """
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


def _replay_sessions() -> None:
    from spark.core.replay import list_replay_sessions

    sessions = list_replay_sessions()
    if not sessions:
        typer.echo("（还没有任何重放记录——先对话一轮）")
        raise typer.Exit(0)
    typer.echo(f"{'会话':<16} {'更新时间':<12} 大小")
    for row in sessions[:30]:
        import datetime as _dt

        stamp = _dt.datetime.fromtimestamp(row["updated_at"]).strftime("%m-%d %H:%M")
        typer.echo(f"{row['session_id']:<16} {stamp:<12} {row['bytes']}")
    typer.echo("\n查看明细：spark replay <会话id> [-t N]")


def _replay_detail(record: dict) -> None:
    import json as _json

    t = record["turn"]
    status = t.get("status", "?")
    typer.echo(f"✦ turn #{t.get('index')}  status={status}  {t.get('duration_ms')}ms  model={record.get('model')}")
    usage = t.get("usage") or {}
    typer.echo(
        f"  tokens: in={usage.get('input_tokens', 0)} out={usage.get('output_tokens', 0)}"
        f" reasoning={usage.get('reasoning_tokens', 0)} ({usage.get('source')})"
    )
    typer.echo(f"  prompt: {(t.get('prompt') or '')[:120]}")
    if t.get("compaction"):
        typer.echo(f"  compaction: {t['compaction']}")
    for call in t.get("tool_calls") or []:
        mark = "ok" if call.get("ok") else ("fail" if call.get("ok") is False else "??")
        typer.echo(f"  [{mark}] {call.get('name')} {_json.dumps(call.get('arguments') or {}, ensure_ascii=False)[:100]}")
    for ap in t.get("approvals") or []:
        typer.echo(f"  审批 {ap.get('tool')}: {ap.get('decision')}")
    text = (t.get("text") or "").strip()
    if text:
        typer.echo("  ── 回复 ──")
        for line in text.splitlines()[:20]:
            typer.echo(f"  {line}")


def _replay_table(records: list[dict]) -> None:
    typer.echo(f"{'#':<4} {'状态':<10} {'耗时ms':<8} {'工具':<6} {'prompt'}")
    for i, record in enumerate(records):
        t = record.get("turn") or {}
        typer.echo(
            f"{i:<4} {str(t.get('status', '?')):<10} {str(t.get('duration_ms', 0)):<8} "
            f"{len(t.get('tool_calls') or []):<6} {(t.get('prompt') or '')[:60]}"
        )
    typer.echo("\n查看明细：spark replay <会话id> -t <N>（--json 输出原始记录）")


@app.command("replay", help="查看 turn 级重放记录（上下文合同 spark.replay/1）")
def replay_cmd(
    session: str = typer.Argument("", help="会话 id（留空 = 列出全部有记录的会话）"),
    turn: int = typer.Option(-1, "--turn", "-t", help="查看第 N 个 turn（0 起）"),
    as_json: bool = typer.Option(False, "--json", help="输出原始 JSON 记录"),
) -> None:
    import json as _json

    from spark.core.replay import load_replays

    if not session:
        _replay_sessions()
        return
    records = load_replays(session)
    if not records:
        typer.echo(f"（会话 {session} 没有重放记录）", err=True)
        raise typer.Exit(1)
    if turn >= 0:
        if turn >= len(records):
            typer.echo(f"（turn 越界：共 {len(records)} 条，0..{len(records) - 1}）", err=True)
            raise typer.Exit(1)
        record = records[turn]
        if as_json:
            typer.echo(_json.dumps(record, ensure_ascii=False, indent=2))
        else:
            _replay_detail(record)
        return
    _replay_table(records)

@app.command("context-profile", help="上下文火焰图——这轮请求的上下文都被谁吃了")
def context_profile_cmd(
    session: str = typer.Option("", "--session", "-s", help="会话 id（留空 = 最近一个）"),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    config: Path | None = typer.Option(None, "--config"),
) -> None:
    from spark.core.context_profile import profile_context
    from spark.store import SessionStore

    cfg = _common_cfg(workdir, config, None, None, None)
    store = SessionStore(default_home() / "sessions.db")
    sid = session
    if not sid:
        rows = store.list_sessions()
        if not rows:
            typer.echo("（没有任何会话——先跑一次对话）", err=True)
            raise typer.Exit(1)
        sid = rows[0]["id"]
        typer.echo(f"（最近会话 {sid}）")
    profile = profile_context(store, sid, workdir.resolve(), cfg)
    typer.echo(profile.render())



