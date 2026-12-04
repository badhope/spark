"""CLI command group: one-click IDE ACP setup."""

from __future__ import annotations

from pathlib import Path

import typer

from spark.errors import ConfigError

ide_app = typer.Typer(help="IDE 一键接入（ACP）", no_args_is_help=True)

ide_app = typer.Typer(help="IDE 一键接入（ACP）", no_args_is_help=True)


@ide_app.command("install", help="把 Spark 写入指定 IDE 的 ACP 配置")
def ide_install_cmd(
    target: str = typer.Argument(..., help="zed | jetbrains | neovim"),
    workdir: Path = typer.Option(Path("."), "--workdir", help="ACP 会话默认工作目录"),
    settings: Path | None = typer.Option(None, "--settings", help="自定义配置路径"),
    command: str = typer.Option("spark", "--command", help="编辑器拉起的可执行文件"),
    force: bool = typer.Option(False, "--force", help="配置损坏或非 Spark 生成时，备份后覆盖"),
) -> None:
    """Write/merge an ACP server entry without clobbering unrelated settings."""
    from spark.ide import install

    try:
        result = install(
            target,
            workdir.resolve(),
            settings_path=settings,
            command=command,
            force=force,
        )
    except ConfigError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(f"✓ {result.target}: {result.path}")
    if result.backup:
        typer.echo(f"  备份: {result.backup}")
    if not result.changed:
        typer.echo("  已是目标配置，无需修改")
    if result.target == "neovim":
        typer.echo(f"  在 Neovim init.lua 中加入：{result.snippet.get('usage')}")
    elif result.target == "jetbrains":
        typer.echo("  在 JetBrains AI Chat → 配置 ACP Agent 中选择 Spark")



__all__ = ["ide_app"]
