"""CLI commands moved out of the monolithic cli module (behaviour unchanged)."""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from spark.config import SparkConfig
    from spark.providers.routing import Budget, TaskType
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



@app.command("opencode", help="读取 OpenCode 项目的 agents/commands/MCP 兼容资产")
def opencode_cmd(
    workdir: Path = typer.Option(Path("."), "--workdir"),
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    """Inspect OpenCode compatibility without starting a model turn."""
    import json as _json

    from spark.opencode_compat import load_project

    project = load_project(workdir.resolve())
    payload: dict[str, Any] = {
        "root": str(project.root),
        "config": str(project.config_path) if project.config_path else None,
        "model": project.model,
        "default_agent": project.default_agent,
        "agents": [
            {
                "name": agent.name,
                "description": agent.description,
                "mode": agent.mode,
                "model": agent.model,
                "denied_tools": agent.denied_tools,
            }
            for agent in project.agents
        ],
        "commands": [
            {"name": command.name, "description": command.description}
            for command in project.commands
        ],
        "mcp_servers": sorted(project.mcp_servers),
        "instructions": project.instructions,
        "errors": project.errors,
    }
    if as_json:
        typer.echo(_json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        typer.echo(f"root: {payload['root']}")
        typer.echo(f"config: {payload['config'] or 'none'}")
        typer.echo(f"agents: {len(payload['agents'])}")
        for agent in payload["agents"]:
            deny = f" deny={','.join(agent['denied_tools'])}" if agent["denied_tools"] else ""
            typer.echo(f"  - {agent['name']}{deny}")
        typer.echo(f"commands: {len(payload['commands'])}")
        for command in payload["commands"]:
            typer.echo(f"  - /{command['name']}")
        typer.echo(f"mcp: {', '.join(payload['mcp_servers']) or 'none'}")
    if project.errors:
        for error in project.errors:
            typer.echo(error, err=True)
        raise typer.Exit(1)


@app.command("route", help="预览模型路由决策（不发起模型请求）")
def route_cmd(
    workdir: Path = typer.Option(Path("."), "--workdir"),
    config: Path | None = typer.Option(None, "--config"),
    tier: str | None = typer.Option(None, "--tier", help="auto | capability | cost | offline"),
    task: str | None = typer.Option(None, "--task"),
    budget: str | None = typer.Option(None, "--budget"),
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    """Show which tier would be chosen and why, including degradation chain."""
    import json

    from spark.providers.routing import describe_decision, route_for_cli

    try:
        cfg = _common_cfg(workdir.resolve(), config, None, None, None)
        decision = route_for_cli(
            cfg,
            tier_class=tier or _runtime_route().get("tier", "auto"),
            task_type=cast("TaskType", task or _runtime_route().get("task", "code")),
            budget=cast("Budget", budget or _runtime_route().get("budget", "medium")),
        )
        payload = dict(describe_decision(decision))
        if as_json:
            typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
            return
        typer.echo(f"tier      {payload['class']} / {payload['tier']}")
        typer.echo(f"model     {payload['model']}")
        typer.echo(f"provider  {payload['provider']}")
        typer.echo(f"reason    {payload['reason']}")
        degraded = payload.get("degraded_from")
        if isinstance(degraded, list) and degraded:
            typer.echo(f"degraded  {', '.join(str(x) for x in degraded)}")
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("providers", help="列出内置 provider 预设（原生 + 国产兼容入口）")
def providers_cmd(
    native_only: bool = typer.Option(False, "--native", help="只显示原生 provider"),
    as_json: bool = typer.Option(False, "--json"),
) -> None:
    import json

    from spark.providers.presets import presets_payload

    rows = presets_payload(native_only=native_only)
    if as_json:
        typer.echo(json.dumps(rows, ensure_ascii=False, indent=2))
        return
    for row in rows:
        marker = "native" if row.get("native") else "compat"
        typer.echo(
            f"{row['id']:<10} {marker:<6} {row['provider']:<14} "
            f"{row['model']}  ({row['api_key_env'] or 'no key'})"
        )


@app.command("wiki", help="从源码结构生成可追溯的本地项目文档（tree-sitter，离线可重复）")
def wiki_cmd(
    workdir: Path = typer.Option(Path("."), "--workdir"),
    refresh: bool = typer.Option(False, "--refresh", help="忽略缓存，全量重建"),
    summarize: bool = typer.Option(False, "--summarize", help="额外用模型生成每个模块的一句话摘要（需要真实 provider）"),
    max_files: int = typer.Option(240, "--max-files", help="最多索引的文件数"),
    out_dir: str = typer.Option(".spark/wiki", "--out-dir", help="输出目录（相对 workdir）"),
    model: str | None = typer.Option(None, "--model"),
    provider: str | None = typer.Option(None, "--provider"),
    config: Path | None = typer.Option(None, "--config"),
) -> None:
    """生成 ``<workdir>/.spark/wiki/``：INDEX.md + 每个模块一份符号表。

    结构事实全部来自 tree-sitter 静态解析，不需要网络、不需要模型，
    产物可 diff；``--summarize`` 才会调用模型补一句摘要。
    """
    from spark.wiki import WikiConfig, build_wiki

    workdir = workdir.resolve()
    if not workdir.is_dir():
        typer.echo(f"not a directory: {workdir}", err=True)
        raise typer.Exit(2)

    summarizer = None
    if summarize:
        cfg = _common_cfg(workdir, config, None, model, provider)
        if cfg.provider.name == "mock":
            typer.echo("--summarize needs a real model; pass --provider/--model", err=True)
            raise typer.Exit(2)
        summarizer = _make_wiki_summarizer(cfg)

    wiki_cfg = WikiConfig(max_files=max(1, max_files), summarize=summarize, out_dir=out_dir)
    stats = build_wiki(workdir, wiki_cfg, summarizer=summarizer, refresh=refresh)
    typer.echo(
        f"✦ Repo Wiki · {stats['modules']} 文件 / {stats['symbols']} 符号 "
        f"（新增或更新 {stats['built']}，命中缓存 {stats['cached']}）"
    )
    typer.echo(f"  {stats['index']}")


def _make_wiki_summarizer(cfg):
    """构造 ``(path, symbols) -> str``；失败由 build_wiki 吞掉并降级。"""
    import asyncio

    from spark.providers.factory import create_provider

    provider = create_provider(cfg)

    def summarize(path: str, symbols) -> str:
        names = ", ".join(s.name for s in symbols[:25])
        prompt = (
            "用一句中文（不超过 40 字）概括这个文件在项目中的职责，不要写代码，不要客套。\n"
            f"文件：{path}\n主要符号：{names}\n"
        )

        async def run() -> str:
            chunks: list[str] = []
            async for chunk in provider.stream(
                messages=[{"role": "user", "content": prompt}],
                tools=None,
            ):
                piece = getattr(chunk, "text", None) or ""
                if piece:
                    chunks.append(piece)
            return "".join(chunks).strip()

        try:
            text = asyncio.run(run())
        except Exception:
            return ""
        return text.splitlines()[0][:200] if text else ""

    return summarize


@app.command("review", help="AI 审查代码变更（默认未提交 diff；--commit/--base 可选范围），只读不改动")
def review_cmd(
    workdir: Path = typer.Option(Path("."), "--workdir"),
    commit: str | None = typer.Option(None, "--commit", help="审查指定 commit/branch（git show）"),
    base: str | None = typer.Option(None, "--base", help="审查 base...HEAD 的全部提交"),
    model: str | None = typer.Option(None, "--model"),
    provider: str | None = typer.Option(None, "--provider"),
    config: Path | None = typer.Option(None, "--config"),
    as_json: bool = typer.Option(False, "--json", help="输出机器可读 JSON（summary + findings）"),
) -> None:
    try:
        workdir = workdir.resolve()
        cfg = _common_cfg(workdir, config, None, model, provider)
        if cfg.provider.name == "mock":
            raise ConfigError(
                "spark review needs a real model; pass --provider openai_compat and --base-url"
            )
        key = require_api_key(cfg)
        if not key:
            raise ConfigError("spark review requires an API key")
        from spark.review import (
            ReviewError,
            ReviewTarget,
            build_review_prompt,
            collect_diff,
            diff_stats,
            merge_reviews,
            parse_review,
            render_review,
            split_diff,
        )

        if commit:
            target = ReviewTarget(mode="commit", commit=commit)
        elif base:
            target = ReviewTarget(mode="base", base=base)
        else:
            target = ReviewTarget(mode="staged")
        try:
            diff = collect_diff(workdir, target)
        except ReviewError as exc:
            typer.echo(str(exc), err=True)
            raise typer.Exit(1) from exc
        stats = diff_stats(workdir, target)

        # 审查轮强制只读：无论用户配置如何，review 都不允许写/执行。
        cfg.agent.approval = "plan-only"
        cfg.agent.sandbox_mode = "sandbox-only"
        store = _store()
        session_id = store.create_session(workdir, cfg.provider.model, title="review")
        chunks = split_diff(diff)
        if len(chunks) > 1:
            typer.echo(f"diff 过大，分 {len(chunks)} 片审查…")
        results = []
        for index, chunk in enumerate(chunks, start=1):
            prompt = build_review_prompt(
                chunk, part=(index, len(chunks)) if len(chunks) > 1 else None
            )
            review = asyncio.run(
                _review_async(
                    prompt,
                    workdir,
                    cfg,
                    store,
                    session_id,
                    close_store=(index == len(chunks)),
                )
            )
            results.append(parse_review(review))
        result = merge_reviews(results) if len(results) > 1 else results[0]
        result.stats = stats
        if as_json:
            import json as _json

            typer.echo(
                _json.dumps(
                    {
                        "summary": result.summary,
                        "findings": [
                            {
                                "severity": f.severity,
                                "file": f.file,
                                "line": f.line,
                                "comment": f.comment,
                            }
                            for f in result.findings
                        ],
                        "stats": stats,
                    },
                    ensure_ascii=False,
                    indent=2,
                )
            )
        else:
            header = f"✦ Spark Review（{target.mode}）"
            if stats:
                header += f" — {stats.get('files', 0)} 文件 +{stats.get('added', 0)}/-{stats.get('removed', 0)}"
            typer.echo(render_review(result, header))
        high = any(f.severity == "high" for f in result.findings)
        raise typer.Exit(2 if high else 0)
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


async def _review_async(
    prompt: str,
    workdir: Path,
    cfg: SparkConfig,
    store: SessionStore,
    session_id: str,
    *,
    close_store: bool = True,
) -> str:
    """Run one read-only review turn.

    ``close_store=False`` when the caller loops over diff chunks: the store is
    shared, and closing it after the first chunk made the second one fail with
    "Cannot operate on a closed database".
    """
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
        final = ""
        async for event in loop.iter_turn(prompt):
            if event.type == "turn_end" and event.text:
                final = event.text
            if event.type == "turn_error" and event.text:
                raise ConfigError(f"review turn failed: {event.text}")
        return final
    finally:
        await bridge.close()
        if close_store:
            store.close()


@app.command("sbom", help="生成 CycloneDX 1.5 SBOM（发布资产与供应链审计用）")
def sbom_cmd(
    out: Path = typer.Option(Path("sbom.json"), "--out", "-o", help="输出路径"),
) -> None:
    from spark.sbom import write_sbom

    data = write_sbom(out)
    typer.echo(f"✦ SBOM: {out} ({len(data['components'])} components, {data['metadata']['component']['version']})")


@app.command("update", help="检查并安装新版本（校验 SHA256；--check 只看不装）")
def update_cmd(
    check: bool = typer.Option(False, "--check", help="只检查是否有新版本，不下载"),
    force: bool = typer.Option(False, "--force", help="即使已是新版也重新安装"),
    api_url: str | None = typer.Option(None, "--api-url", help="自定义 Release API（内网镜像）"),
    channel: str = typer.Option(
        "stable", "--channel", help="发布通道：stable（默认）或 canary（含预发布）"
    ),
) -> None:
    from spark import updater

    if channel not in {"stable", "canary"}:
        typer.echo("--channel 只支持 stable / canary", err=True)
        raise typer.Exit(1)
    try:
        release = updater.fetch_latest(api_url or updater.RELEASE_API, channel=channel)
    except updater.UpdateError as exc:
        typer.echo(f"检查更新失败：{exc}", err=True)
        raise typer.Exit(1) from exc
    local = _installed_version()
    typer.echo(f"当前版本：{local}")
    typer.echo(f"最新版本：{release.version}")
    newer = updater.is_newer(release.version, local)
    if not newer and not force:
        typer.echo("已是最新版本。")
        return
    if check:
        typer.echo(f"有新版本可用：{updater.release_page_url(release.tag)}")
        return
    if getattr(sys, "frozen", False) is False:
        typer.echo(
            "当前是源码/pip 安装，请用 `pip install -U spark-agent` 升级；"
            "打包版可直接 `spark update`。"
        )
        raise typer.Exit(2)
    try:
        asset = updater.select_asset(release)
        sums_asset = next(
            (a for a in release.assets if a["name"].lower() == "sha256sums"), None
        )
        if sums_asset is None:
            raise updater.UpdateError("该 Release 未提供 SHA256SUMS，拒绝安装未校验的产物")
        with tempfile.TemporaryDirectory(prefix="spark-update-") as tmp:
            tmpdir = Path(tmp)
            sums_path = updater.download(sums_asset["url"], tmpdir / "SHA256SUMS")
            sums = updater.parse_sha256sums(sums_path.read_text(encoding="utf-8"))
            archive = updater.download(asset["url"], tmpdir / asset["name"])
            updater.verify(archive, sums, asset["name"])
            backup = updater.install_archive(archive, updater.current_executable())
        typer.echo(f"已更新到 {release.version}（旧版本备份：{backup}）")
        typer.echo("重新启动 spark 以使用新版本。")
    except updater.UpdateError as exc:
        typer.echo(f"更新失败：{exc}", err=True)
        raise typer.Exit(1) from exc


