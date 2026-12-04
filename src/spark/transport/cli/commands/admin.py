"""CLI commands moved out of the monolithic cli module (behaviour unchanged)."""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from spark.config import SparkConfig

import typer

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
probe_provider = _make_proxy("probe_provider")
_installed_version = _make_proxy("_installed_version")

def _runtime_route():
    import spark.cli as cli

    return cli._RUNTIME_ROUTE


def _workdir_sandbox(workdir: Path, cfg):
    from spark.sandbox import WorkdirSandbox

    return WorkdirSandbox(workdir, cfg)


def _spark_config():
    from spark.config import SparkConfig

    return SparkConfig()



@app.command("init")
def init_cmd(
    config: Path | None = typer.Option(None, "--config", help="写入的配置文件路径"),
    base_url: str | None = typer.Option(
        None, "--base-url", help="模型接口地址，例如 https://api.agnes-ai.cn/v1"
    ),
    model: str | None = typer.Option(None, "--model", help="模型名"),
    api_key: str | None = typer.Option(
        None, "--api-key", help="API Key（不会回显）"
    ),
    provider: str | None = typer.Option(
        None, "--provider", help="openai_compat | ollama | mock"
    ),
    approval: str | None = typer.Option(
        None, "--approval", help="full-auto | auto-edit | approve-plan | suggest | plan-only | manual"
    ),
    sandbox_mode: str | None = typer.Option(
        None,
        "--sandbox-mode",
        help="sandbox-only | workspace | full-access | unrestricted",
    ),
    probe: bool = typer.Option(True, "--probe/--no-probe", help="保存后立即测试连通性"),
) -> None:
    """Interactive setup: write provider credentials and verify them."""
    from spark.onboard import SetupError

    typer.echo(banner("首次配置向导"))
    try:
        workdir = Path.cwd()
        path = ensure_skeleton(config)
        cfg = read_config(config, workdir)
        changed = apply_setup(
            cfg,
            base_url=base_url,
            model=model,
            api_key=api_key,
            provider=provider,
            approval=approval,
            sandbox_mode=sandbox_mode,
        )
        if not changed:
            if not sys.stdin.isatty():
                typer.echo(
                    "未提供任何配置项。使用 --base-url / --model / --api-key 指定，或直接编辑："
                )
                typer.echo(str(path))
                raise typer.Exit(2)
            _prompt_setup(cfg)
            changed = ["interactive"]
        written = save(cfg, config)
        typer.echo(f"已写入配置：{written}")
        for name in changed:
            typer.echo(f"  更新 {name}")
        typer.echo(
            f"  API Key：{'已设置（已隐藏）' if cfg.provider.api_key else '未设置'}"
        )
        if not probe:
            return
        typer.echo("正在测试连通性…")
        key = cfg.provider.api_key or env_api_key(cfg) or ""
        result = asyncio.run(
            probe_provider(
                base_url=cfg.provider.base_url,
                api_key=key,
                model=cfg.provider.model,
                rounds=1,
            )
        )
        if result.ok:
            typer.echo(f"连通性正常（{result.latency_ms} ms）")
        else:
            typer.echo(f"连通性失败：{result.error or '未知错误'}", err=True)
            typer.echo("可用 spark doctor 查看完整诊断。", err=True)
            raise typer.Exit(1)
    except SetupError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc


def _prompt_setup(cfg: SparkConfig) -> None:
    import getpass

    typer.echo("Spark 首次配置（直接回车跳过该项）")
    url = typer.prompt("模型接口地址", default=cfg.provider.base_url)
    cfg.provider.base_url = url.rstrip("/")
    cfg.provider.model = typer.prompt("模型名", default=cfg.provider.model)
    key = getpass.getpass("API Key（输入不回显，留空则不设置）: ").strip()
    if key:
        cfg.provider.api_key = key


def _perm_ok() -> bool:
    """配置文件权限是否达标：POSIX = 0600；Windows = ACL 收紧到仅当前用户。"""
    from spark.config import default_config_path, win_acl_restricted

    f = default_config_path()  # 动态：遵守 SPARK_HOME
    if sys.platform == "win32":
        return f.exists() and win_acl_restricted(f)
    import stat

    try:
        return stat.S_IMODE(f.stat().st_mode) == 0o600
    except OSError:
        return False


@app.command("browser-doctor")
def browser_doctor_cmd(
    workdir: Path = typer.Option(Path("."), "--workdir"),
    config: Path | None = typer.Option(None, "--config"),
    as_json: bool = typer.Option(False, "--json", help="输出机器可读 JSON"),
) -> None:
    """检查当前浏览器引擎能否真实启动并渲染页面。"""
    import json as _json

    from spark.tools.browser import diagnose_browser

    resolved = workdir.resolve()
    cfg = read_config(config, resolved)
    result = diagnose_browser(cfg)
    if as_json:
        typer.echo(_json.dumps(result, ensure_ascii=False, indent=2))
    else:
        typer.echo(banner("浏览器体检"))
        typer.echo(f"  引擎：{result['engine']}（{result['family']}）")
        typer.echo(f"  Playwright 浏览器目录：{result.get('browsers_path') or '(默认)'}")
        if result.get("version"):
            typer.echo(f"  浏览器版本：{result['version']}")
        if result.get("ok"):
            typer.echo(f"  [ok] 已渲染测试页：{result.get('title')}")
        else:
            typer.echo(f"  [bad] {result.get('error') or '启动失败'}", err=True)
            typer.echo(f"  修复：{result.get('hint') or '运行 spark doctor'}", err=True)
    if not result.get("ok"):
        raise typer.Exit(1)


@app.command("code-intel")
def code_intel_cmd(
    workdir: Path = typer.Option(Path("."), "--workdir"),
    as_json: bool = typer.Option(False, "--json", help="输出机器可读 JSON"),
    strict: bool = typer.Option(False, "--strict", help="外部代码智能全部不可用时返回非 0"),
) -> None:
    """检查 ast-grep / Serena / Repomix 与项目语言服务器。"""
    import json as _json

    from spark.code_intel import diagnose_code_intel

    result = diagnose_code_intel(workdir)
    if as_json:
        typer.echo(_json.dumps(result, ensure_ascii=False, indent=2))
    else:
        typer.echo(banner("代码智能体检"))
        for check in result["checks"]:
            mark = "[ok]" if check["ok"] else "[bad]"
            typer.echo(f"  {mark} {check['label']}：{check['detail']}")
            if not check["ok"] and check["hint"]:
                typer.echo(f"       修复：{check['hint']}")
        if result["languages"]:
            typer.echo(
                "  项目语言："
                + "、".join(item["language"] for item in result["languages"])
            )
        if result["ok"]:
            typer.echo("  结论：至少一条外部深度检索可用；原生 find_symbol 始终可用。")
        else:
            typer.echo("  结论：外部深度检索未就绪；仍可用原生 find_symbol。")
    if strict and not result["ok"]:
        raise typer.Exit(1)


def _doctor_fix(config: Path | None, resolved: Path) -> None:
    from spark import selfheal

    try:
        repair_cfg = read_config(config, resolved)
    except SparkError:
        # The config itself is unreadable — repair still needs a config
        # object, and rebuilding the file is exactly what it should do.
        repair_cfg = _spark_config()
    report = selfheal.repair(
        repair_cfg,
        workdir=resolved,
        config_path=config or (default_home() / "config.toml"),
    )
    for action in report["actions"]:
        mark = "已修复" if action["applied"] else "未修复"
        detail = f"（{action['detail']}）" if action.get("detail") else ""
        error = f"：{action['error']}" if action.get("error") else ""
        typer.echo(f"  {mark} {action['kind']} {detail}{error}")
    if not any(a["applied"] for a in report["actions"]):
        typer.echo("  没有需要自动修复的项")


def _doctor_probe(cfg: SparkConfig) -> list[tuple[str, str, str]]:
    if cfg.provider.name == "mock":
        return []
    key = cfg.provider.api_key or env_api_key(cfg)
    if not key:
        return []
    result = asyncio.run(
        probe_provider(
            base_url=cfg.provider.base_url,
            api_key=key,
            model=cfg.provider.model,
            rounds=1,
        )
    )
    if result.ok:
        return [("ok", f"模型连通正常（{result.latency_ms} ms）", "")]
    return [
        (
            "bad",
            f"模型连通失败：{result.error or '未知错误'}",
            "核对 base_url / 模型名 / 密钥，或运行 spark init 重新配置",
        )
    ]


def _doctor_backup() -> None:
    import time as _time

    from spark.store import SessionStore

    db = default_home() / "sessions.db"
    if not db.exists():
        typer.echo("  跳过：还没有会话数据库", err=True)
        return
    stamp = _time.strftime("%Y%m%d-%H%M%S")
    target = default_home() / "backups" / f"sessions-{stamp}.db"
    store = SessionStore(db)
    try:
        out = store.backup_to(target)
        typer.echo(
            f"  已备份：{out}（{_human_size(out.stat().st_size)}，schema v{store.schema_version()}）"
        )
    finally:
        store.close()


def _doctor_update_rows() -> list[tuple[str, str, str]]:
    from spark import updater

    try:
        latest = updater.check_cached(default_home())
    except Exception:  # aqg: top-level boundary — 更新检查永不影响 doctor 结果
        latest = None
    if not latest:
        return []
    return [
        (
            "warn",
            f"有新版本可用：{latest}（当前 {_installed_version()}）",
            "运行 spark update 升级（打包版），或 pip install -U spark-agent",
        )
    ]


@app.command("doctor")
def doctor_cmd(
    workdir: Path = typer.Option(Path("."), "--workdir"),
    config: Path | None = typer.Option(None, "--config"),
    probe: bool = typer.Option(True, "--probe/--no-probe", help="实际调用一次模型验证"),
    fix: bool = typer.Option(False, "--fix", help="自动修复可安全修复的问题（建目录/重建配置/备份损坏配置）"),
    backup: bool = typer.Option(
        False, "--backup", help="备份会话数据库到 ~/.spark/backups/（VACUUM INTO，可在线执行）"
    ),
    as_json: bool = typer.Option(False, "--json", help="输出机器可读 JSON"),
    check_updates: bool = typer.Option(
        True, "--check-updates/--no-check-updates", help="检查是否有新版本（24h 缓存）"
    ),
) -> None:
    """Diagnose configuration and print actionable fixes."""
    typer.echo(banner("配置体检"))
    try:
        resolved = workdir.resolve()
    except OSError as exc:
        typer.echo(f"工作目录无效：{exc}", err=True)
        raise typer.Exit(1) from exc
    if fix:
        _doctor_fix(config, resolved)
    try:
        cfg = read_config(config, resolved)
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    rows = check_health(
        cfg, workdir=resolved, config_path=config or (default_home() / "config.toml")
    )
    if probe:
        rows.extend(_doctor_probe(cfg))
    if backup:
        _doctor_backup()
    if check_updates:
        rows.extend(_doctor_update_rows())
    typer.echo(render_health(rows, as_json=as_json))
    raise typer.Exit(health_exit_code(rows))

def _dir_size(path: Path) -> int:
    """目录/文件的累计字节数；统计失败按 0 处理（不能因为权限卡住卸载）。"""
    try:
        if path.is_file():
            return path.stat().st_size
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    except OSError:
        return 0


def _human_size(num: int) -> str:
    size = float(num)
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size:.1f} GB"


def _home_inventory(home: Path) -> list[tuple[str, int]]:
    """Spark home 顶层落点清单（名称, 字节数），按名字排序；不存在则空。"""
    if not home.is_dir():
        return []
    items = [(p.name, _dir_size(p)) for p in home.iterdir()]
    return sorted(items, key=lambda item: item[0])


_UNINSTALL_PROTECTED = {
    Path("/"),
    Path("/tmp"),
    Path("/private/tmp"),
    Path("/var"),
    Path("/private/var"),
    Path("/var/tmp"),
    Path("/private/etc"),
    Path("/etc"),
    Path("/etc"),
    Path("/usr"),
    Path("/bin"),
    Path("/sbin"),
    Path("/lib"),
    Path("/lib64"),
    Path("/boot"),
    Path("/dev"),
    Path("/proc"),
    Path("/sys"),
    Path("/run"),
    Path("/home"),
    Path("/root"),
    Path("/opt"),
    Path("/srv"),
    Path("/mnt"),
    Path("/media"),
}


def _uninstall_refusal(home: Path) -> str:
    """返回拒绝删除的原因；空字符串表示可以继续。"""
    resolved = home.resolve()
    user_home = Path.home().resolve()
    # ``/tmp`` is not a path that exists on Windows; protect the platform's
    # actual temp root as well, or ``SPARK_HOME=%TEMP%`` could wipe it.
    temp_root = Path(tempfile.gettempdir()).resolve()
    if (
        resolved == temp_root
        or resolved in _UNINSTALL_PROTECTED
        or resolved in (user_home, user_home.parent)
    ):
        return (
            f"拒绝删除：{resolved} 不是典型的 Spark 数据目录（应为 ~/.spark 或 "
            "$SPARK_HOME 指向的专用目录）。请核对 SPARK_HOME 后重试。"
        )
    if resolved.parent == resolved:
        return f"拒绝删除：{resolved} 是系统根目录。请核对 SPARK_HOME 后重试。"
    if resolved.parent == Path(resolved.anchor):
        return (
            f"拒绝删除：{resolved} 位于系统根目录顶层，不能当作 Spark 数据目录清理。"
            "请核对 SPARK_HOME 后重试。"
        )
    if resolved == Path.cwd().resolve():
        return f"拒绝删除：{resolved} 是当前工作目录，不能当作 Spark 数据目录清理。"
    return ""


@app.command("uninstall", help="清除 Spark 全部本地数据（配置/会话/记忆/知识库），先列清单再确认")
def uninstall_cmd(
    yes: bool = typer.Option(False, "--yes", "-y", help="跳过确认，直接删除"),
    list_only: bool = typer.Option(
        False, "--list", help="只打印将删除的清单，不做任何改动"
    ),
) -> None:
    """Remove every on-disk artifact under the Spark home directory.

    Spark 不自建 venv：Python 包本身属于安装它的环境，请用
    ``pip uninstall spark-agent``（或对应包管理器）移除；这里清的是数据。
    """
    home = default_home()
    refusal = _uninstall_refusal(home)
    if refusal:
        typer.echo(refusal, err=True)
        raise typer.Exit(2)
    inventory = _home_inventory(home)
    if not inventory:
        typer.echo(f"{home} 不存在或已是空目录，没有可清理的数据")
        return
    total = sum(size for _, size in inventory)
    typer.echo(banner("卸载 Spark"))
    typer.echo(f"数据目录：{home}")
    for name, size in inventory:
        typer.echo(f"  - {name}（{_human_size(size)}）")
    typer.echo(f"共 {len(inventory)} 项，合计 {_human_size(total)}")
    typer.echo(
        "提示：Python 包本身不在这里，卸载请另执行 pip uninstall spark-agent；"
        "各项目内的 .spark/ 工作区文件不受影响"
    )
    if list_only:
        return
    # 防御性守卫在列表/确认/删除之前执行：SPARK_HOME 指向 /tmp、家目录、
    # 系统根目录或当前项目目录时，一个环境变量写错不该有能力删掉整棵目录。
    if not yes and not typer.confirm("确认删除以上全部数据？此操作不可恢复"):
        typer.echo("已取消，未删除任何文件")
        return
    try:
        import shutil

        shutil.rmtree(home)
    except OSError as exc:
        typer.echo(f"删除失败：{exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"已删除 {home}")


@app.command("a2a-serve", help="以 A2A 协议（Agent2Agent）暴露本 agent，供跨编排器调用")
def a2a_serve_cmd(
    workdir: Path = typer.Option(Path("."), "--workdir"),
    host: str = typer.Option("127.0.0.1", "--host", help="监听地址（默认仅本机）"),
    port: int = typer.Option(41241, "--port", help="监听端口（0 = 随机）"),
    approval: str = typer.Option(
        "full-auto", "--approval", help="无人值守服务的审批模式（默认 full-auto）"
    ),
) -> None:
    """Serve the agent over the A2A protocol (JSON-RPC over HTTP).

    Agent Card 在 /.well-known/agent-card.json；message/send 为非流式实现。
    """
    from spark.config import load_config as _load

    try:
        cfg = _load(workdir=workdir.resolve(), approval=approval)  # type: ignore[arg-type]
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    from spark.a2a_server import serve_a2a

    try:
        server, base_url = serve_a2a(workdir.resolve(), cfg, host=host, port=port)
    except OSError as exc:
        typer.echo(f"A2A server 启动失败：{exc}", err=True)
        raise typer.Exit(1) from exc
    typer.echo(f"✦ Spark A2A  →  {base_url}")
    typer.echo(f"  Agent Card: {base_url}/.well-known/agent-card.json")
    typer.echo("  Ctrl+C 停止")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()



