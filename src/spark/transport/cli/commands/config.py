"""CLI command group: inspect and mutate config.toml."""

from __future__ import annotations

from pathlib import Path

import typer

from spark.errors import SparkError


def _read_config(config: Path | None, workdir: Path):
    from spark.cli import read_config

    return read_config(config, workdir)


def _config_as_dict(cfg):
    from spark.cli import config_as_dict

    return config_as_dict(cfg)


def _render_config_text(cfg):
    from spark.cli import render_config_text

    return render_config_text(cfg)


def _set_value(cfg, key: str, value: str) -> None:
    from spark.cli import set_value

    set_value(cfg, key, value)


def _save(cfg, config: Path | None):
    from spark.cli import save

    return save(cfg, config)


def _default_home():
    from spark.cli import default_home

    return default_home()


config_app = typer.Typer(help="查看或修改配置", no_args_is_help=True)

config_app = typer.Typer(help="查看或修改配置", no_args_is_help=True)


@config_app.command("show")
def config_show_cmd(
    workdir: Path = typer.Option(Path("."), "--workdir"),
    config: Path | None = typer.Option(None, "--config"),
    as_json: bool = typer.Option(False, "--json", help="输出机器可读 JSON"),
) -> None:
    """Print the effective configuration with secrets masked."""
    try:
        cfg = _read_config(config, workdir.resolve())
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    if as_json:
        import json

        typer.echo(json.dumps(_config_as_dict(cfg), ensure_ascii=False, indent=2))
        return
    typer.echo(_render_config_text(cfg))


@config_app.command("set")
def config_set_cmd(
    key: str = typer.Argument(..., help="点号路径，例如 agent.max_repeat_calls"),
    value: str = typer.Argument(..., help="新值"),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    config: Path | None = typer.Option(None, "--config"),
) -> None:
    """Set one configuration value and persist it."""
    from spark.onboard import SetupError

    try:
        cfg = _read_config(config, workdir.resolve())
        _set_value(cfg, key, value)
        written = _save(cfg, config)
    except SetupError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(1) from exc
    shown = "*" * len(value) if key.endswith("api_key") else value
    typer.echo(f"{key} = {shown}")
    typer.echo(f"已保存到 {written}")


@config_app.command("path", help="输出当前使用的配置文件绝对路径")
def config_path_cmd() -> None:
    """Print the configuration file location."""
    typer.echo(str(_default_home() / "config.toml"))



__all__ = ["config_app"]
