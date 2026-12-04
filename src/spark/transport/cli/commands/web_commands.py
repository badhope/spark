"""CLI commands moved out of the monolithic cli module (behaviour unchanged)."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from spark.config import ProviderName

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



@app.command("web")
def web_cmd(
    workdir: Path | None = typer.Option(
        None,
        "--workdir",
        dir_okay=True,
        file_okay=False,
        help="工作目录；省略时源码目录自动切到 ~/SparkProjects",
    ),
    approval: str | None = typer.Option(
        None,
        "--approval",
        help="full-auto | auto-edit | approve-plan | suggest | plan-only | manual（默认 full-auto，全局自动通过）",
    ),
    model: str | None = typer.Option(None, "--model"),
    provider: str | None = typer.Option(None, "--provider"),
    config: Path | None = typer.Option(None, "--config"),
    sandbox_mode: str | None = typer.Option(
        None,
        "--sandbox-mode",
        help="sandbox-only | workspace | full-access | unrestricted",
    ),
    host: str = typer.Option(
        "127.0.0.1",
        "--host",
        help="默认仅本机可访问；改为 0.0.0.0 会把控制面暴露到局域网/公网，风险自负",
    ),
    port: int | None = typer.Option(
        None, "--port", help="监听端口；省略时从 8000 起自动选择可用端口"
    ),
    public_url: str = typer.Option(
        "",
        "--public-url",
        envvar="SPARK_PUBLIC_URL",
        help="公网入口（例如 https://spark.example.com），用于生成手机远程链接；需自建 HTTPS 反向代理并保留 Host",
    ),
    add_dir: list[Path] = typer.Option(
        None,
        "--add-dir",
        help="额外可读写的目录（可重复）；只放行文件读写，不放宽 shell 越界",
    ),
) -> None:
    try:
        workdir, notice = _resolve_app_workdir(workdir)
        if notice:
            typer.echo(f"✦ {notice}")
        cfg = _common_cfg(
            workdir, config, approval, model, provider,
            sandbox_mode=sandbox_mode, add_dirs=add_dir,
        )
        store = _store()
        from spark.web.server import build_web_server
        from spark.web.utils import _port_in_use, pick_free_port

        if port is None:
            port = pick_free_port(host, 8000)
        elif _port_in_use(host, port):
            typer.echo(
                f"端口 {port} 已被占用；省略 --port 可自动选择可用端口。", err=True
            )
            raise typer.Exit(1)
        server, state = build_web_server(
            workdir=workdir,
            cfg=cfg,
            store=store,
            host=host,
            port=port,
            public_url=public_url,
        )
        typer.echo(f"✦ Spark Web  →  http://{host}:{port}")
        if public_url:
            typer.echo(f"✦ 远程公网入口 → {state.remote_access.public_url}")
            typer.echo("  该入口必须由你的 HTTPS 反向代理转发到本服务，并保留原始 Host。")
        if host not in {"127.0.0.1", "localhost", "::1"}:
            pair = state.pairing.new_code()
            typer.echo(
                f"✦ 远程配对码（5 分钟内有效）: {pair['code']}\n"
                f"  手机打开 http://{host}:{port}，在远程解锁页输入配对码；\n"
                f"  配对成功后设备获得 7 天独立令牌。"
            )
            typer.echo(
                f"✦ 破窗控制令牌（X-Spark-Token，仅应急）: {state.control_token}"
            )
        try:
            server.serve_forever()
        finally:
            store.close()
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("pair")
def pair_cmd(port: int = typer.Option(8080, help="本地 Spark Web 端口")) -> None:
    """在服务器本机生成一次性远程配对码（调用 127.0.0.1 上的 Web 服务）。"""
    import json as _json
    import urllib.request

    url = f"http://127.0.0.1:{port}/api/pair/code"
    req = urllib.request.Request(
        url, data=b"{}", headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = _json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001 - surface the real reason to the operator
        typer.echo(f"无法连接本地 Spark Web（127.0.0.1:{port}）：{exc}", err=True)
        raise typer.Exit(1) from exc
    code = str(data.get("code") or "")
    ttl = int(data.get("ttl_sec") or 300)
    typer.echo(f"✦ 配对码：{code}（{max(1, ttl // 60)} 分钟内有效，仅可使用一次）")
    typer.echo(f"  手机打开 Spark 登录页输入；或访问 https://你的域名/#pair={code}")


@app.command("devices")
def devices_cmd(port: int = typer.Option(8080, help="本地 Spark Web 端口")) -> None:
    """列出已授权的远程设备（需在服务器本机执行）。"""
    import json as _json
    import urllib.request

    url = f"http://127.0.0.1:{port}/api/pair/devices"
    try:
        with urllib.request.urlopen(url, timeout=8) as resp:
            data = _json.loads(resp.read().decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        typer.echo(f"无法连接本地 Spark Web（127.0.0.1:{port}）：{exc}", err=True)
        raise typer.Exit(1) from exc
    rows = data.get("devices") or []
    if not rows:
        typer.echo("尚无已授权设备。")
        return
    for item in rows:
        flag = "在线" if item.get("online") else "离线"
        typer.echo(
            f"- {item.get('name')}  [{flag}]  最近 {item.get('last_seen_at')}  "
            f"scope={item.get('scope')}  id={item.get('id')}"
        )


@app.command("mcp-serve")
def mcp_serve_cmd(
    workdir: Path = typer.Option(Path("."), "--workdir"),
    approval: str | None = typer.Option(
        None,
        "--approval",
        help="full-auto | auto-edit | approve-plan | suggest | plan-only | manual（默认 full-auto，全局自动通过）",
    ),
    model: str | None = typer.Option(None, "--model"),
    provider: str | None = typer.Option(None, "--provider"),
    config: Path | None = typer.Option(None, "--config"),
    sandbox_mode: str | None = typer.Option(
        None,
        "--sandbox-mode",
        help="sandbox-only | workspace | full-access | unrestricted",
    ),
    port: int | None = typer.Option(
        None,
        "--port",
        help="提供时以 streamable HTTP 模式在 127.0.0.1:<port> 运行；否则 stdio",
    ),
) -> None:
    """把 spark 内建工具反向暴露为 MCP server（stdio / streamable HTTP）。"""
    try:
        workdir = workdir.resolve()
        cfg = _common_cfg(
            workdir, config, approval, model, provider, sandbox_mode=sandbox_mode
        )
        from spark.mcp_expose import build_mcp_server

        server = build_mcp_server(str(workdir), cfg)
        if port:
            import uvicorn

            app = server.streamable_http_app()
            uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")
        else:
            server.run(transport="stdio")
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("inline", help="编辑器的内联编辑桥：选中代码 + 指令，返回替换文本，可选 -apply 写回")
def inline_cmd(
    path: Path = typer.Argument(..., help="目标文件（相对 workdir 或绝对路径）"),
    instruction: str = typer.Option(..., "--instruction", "-i", help="自然语言修改指令"),
    selection: str = typer.Option("", "--selection", help="选中文本；与 --start-line/--end-line 二选一"),
    start_line: int = typer.Option(0, "--start-line", help="1-based 起始行（含）"),
    end_line: int = typer.Option(0, "--end-line", help="1-based 结束行（含）"),
    mode: str = typer.Option("edit", "--mode", help="edit | nes"),
    apply_edit: bool = typer.Option(False, "--apply", help="确认后写回文件；默认只打印"),
    json_output: bool = typer.Option(False, "--json", help="输出 JSON，供编辑器解析"),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    config: Path | None = typer.Option(None, "--config"),
    model: str | None = typer.Option(None, "--model"),
    provider: str | None = typer.Option(None, "--provider"),
) -> None:
    """Non-native editors (JetBrains External Tools / Neovim :!) use this bridge."""
    import hashlib
    import json as _json

    try:
        wd = workdir.resolve()
        target = Path(path)
        if not target.is_absolute():
            target = wd / target
        target = target.resolve()
        try:
            target.relative_to(wd)
        except ValueError as exc:
            raise ConfigError(f"inline target escapes workdir: {target}") from exc
        text = target.read_text(encoding="utf-8")
        if selection:
            selected = selection
        elif start_line and end_line:
            lines = text.splitlines(keepends=True)
            if start_line < 1 or end_line < start_line or end_line > len(lines):
                raise ConfigError("invalid line range")
            selected = "".join(lines[start_line - 1 : end_line])
        else:
            raise ConfigError("provide --selection or --start-line/--end-line")
        cfg = _common_cfg(wd, config, None, model, provider)
        from spark.asyncutil import run_coroutine_sync
        from spark.inline_edit import generate_inline_edit
        from spark.providers.factory import create_provider

        result = run_coroutine_sync(
            generate_inline_edit(
                create_provider(cfg),
                {
                    "mode": "nes" if mode == "nes" else "edit",
                    "path": str(target.relative_to(wd)),
                    "language": target.suffix.lstrip("."),
                    "selected": selected,
                    "instruction": instruction,
                },
            ),
            timeout=120,
        )
        replacement = str(result.get("text") or "")
        changed = False
        if apply_edit:
            count = text.count(selected)
            if count != 1:
                raise ConfigError(f"selection matched {count} times; refusing to guess")
            target.write_text(text.replace(selected, replacement, 1), encoding="utf-8")
            changed = True
        payload = {
            "ok": bool(result.get("ok")),
            "text": replacement,
            "changed": changed,
            "base_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
            "latency_ms": result.get("latency_ms"),
        }
        if json_output:
            typer.echo(_json.dumps(payload, ensure_ascii=False))
        else:
            typer.echo(replacement, nl=False)
    except SparkError as exc:
        raise typer.Exit(exc.exit_code) from exc
    except OSError as exc:
        typer.echo(f"inline failed: {exc}", err=True)
        raise typer.Exit(1) from exc


@app.command("acp", help="以 ACP（Agent Client Protocol）agent 身份在 stdio 上运行，供 Zed 等 IDE 拉起")
def acp_cmd(
    workdir: Path = typer.Option(Path("."), "--workdir"),
    approval: str | None = typer.Option(
        None,
        "--approval",
        help="full-auto | auto-edit | approve-plan | suggest | plan-only | manual",
    ),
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
    """stdio 上跑 ACP JSON-RPC（stdout 是协议通道，日志只走 stderr）。"""
    try:
        workdir = workdir.resolve()
        cfg = _common_cfg(
            workdir, config, approval, model, provider, sandbox_mode=sandbox_mode
        )
        from spark.acp_server import run_stdio

        run_stdio(workdir, cfg)
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("desktop")
def desktop_cmd(
    workdir: Path | None = typer.Option(
        None,
        "--workdir",
        help="工作目录；省略时源码目录自动切到 ~/SparkProjects",
    ),
    approval: str | None = typer.Option(
        None,
        "--approval",
        help="full-auto | auto-edit | approve-plan | suggest | plan-only | manual（默认 full-auto，全局自动通过）",
    ),
    model: str | None = typer.Option(None, "--model"),
    provider: str | None = typer.Option(None, "--provider"),
    config: Path | None = typer.Option(None, "--config"),
    sandbox_mode: str | None = typer.Option(
        None,
        "--sandbox-mode",
        help="sandbox-only | workspace | full-access | unrestricted",
    ),
    port: int | None = typer.Option(
        None, "--port", help="本机服务监听端口；省略时自动选择可用端口"
    ),
    width: int = typer.Option(1280, "--width", help="窗口宽度"),
    height: int = typer.Option(832, "--height", help="窗口高度"),
) -> None:
    """在原生窗口中打开 Spark（固定绑定 127.0.0.1；要暴露局域网请用 spark web）。"""
    try:
        workdir, notice = _resolve_app_workdir(workdir)
        if notice:
            typer.echo(f"✦ {notice}")
        cfg = _common_cfg(
            workdir, config, approval, model, provider, sandbox_mode=sandbox_mode
        )
        store = _store()
        from spark.desktop import run_desktop

        code = run_desktop(
            workdir=workdir, cfg=cfg, store=store, port=port, width=width, height=height
        )
        raise typer.Exit(code)
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


@app.command("test")
def test_cmd(
    workdir: Path = typer.Option(Path("."), "--workdir"),
    model: str | None = typer.Option(None, "--model"),
    provider: str | None = typer.Option(None, "--provider"),
    config: Path | None = typer.Option(None, "--config"),
    base_url: str | None = typer.Option(None, "--base-url"),
    api_key: str | None = typer.Option(
        None, "--api-key", help="User API key for the custom endpoint"
    ),
    rounds: int = typer.Option(2, "--rounds"),
) -> None:
    """Probe a custom OpenAI-compatible model and print real response text."""
    try:
        workdir = workdir.resolve()
        cfg = load_config(
            config_path=config,
            workdir=workdir,
            model=model,
            provider=cast("ProviderName", provider),
        )
        if base_url:
            cfg.provider.base_url = base_url
            cfg.provider.name = "openai_compat"
        if api_key:
            cfg.provider.api_key = api_key
        if cfg.provider.name == "mock":
            raise ConfigError(
                "spark test needs a real model; pass --provider openai_compat and --base-url"
            )
        key = require_api_key(cfg)
        result = asyncio.run(
            probe_provider(
                base_url=cfg.provider.base_url,
                api_key=key or "",
                model=cfg.provider.model,
                rounds=rounds,
            )
        )
        if result.ok:
            typer.echo("OK")
            typer.echo(f"model: {result.model}")
            typer.echo(f"base_url: {result.base_url}")
            typer.echo(f"latency_ms: {result.latency_ms}")
            typer.echo(f"rounds: {result.rounds}")
            typer.echo("content:")
            typer.echo(result.content)
            typer.echo("stream_content:")
            typer.echo(result.stream_content)
            raise typer.Exit(0)
        typer.echo("FAIL", err=True)
        typer.echo(result.error or "probe failed", err=True)
        if result.content:
            typer.echo("partial content:", err=True)
            typer.echo(result.content, err=True)
        raise typer.Exit(1)
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(exc.exit_code) from exc


