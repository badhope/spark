"""Shared lazy helpers for the split CLI command modules.

The command modules were carved out of ``spark.cli`` to keep import time low.
They still need a few functions defined on the root module; these proxies
resolve them at call time, which preserves the old binding and avoids a
circular import at module load.
"""
from __future__ import annotations

import asyncio
from pathlib import Path

import typer


def make_proxy(name: str):
    def proxy(*args, **kwargs):
        import spark.cli as cli

        return getattr(cli, name)(*args, **kwargs)

    proxy.__name__ = name
    return proxy


def runtime_route() -> dict:
    import spark.cli as cli

    return cli._RUNTIME_ROUTE


def workdir_sandbox(workdir: Path, cfg):
    from spark.sandbox import WorkdirSandbox

    return WorkdirSandbox(workdir, cfg)


def installed_version() -> str:
    """源码内的版本优先，打包元数据只做兜底。

    反过来会踩坑：旧的 editable 安装留下的 ``spark_agent-1.5.0.dist-info``
    会让 ``spark --version`` 永远报旧版本，而源码早已经是 1.5.9。
    """
    from importlib.metadata import PackageNotFoundError, version

    from spark import __version__

    if __version__ and __version__ != "0.0.0":
        return __version__
    try:
        return version("spark-agent")
    except PackageNotFoundError:
        return "development build"


def probe_configured_endpoint(config: Path | None, workdir: Path) -> None:
    """List the configured endpoint's models and report which ones answer."""
    import spark.cli as cli
    from spark.config import require_api_key
    from spark.errors import SparkError
    from spark.providers.probe import list_models, probe_provider

    try:
        resolved = workdir.resolve()
        cfg = cli.read_config(config, resolved)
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
            reason = (result.error or "unknown")[:60].replace("\n", " ")
            typer.echo(f"{mid[:34]:<34} {'不可用':<10} {reason}")
    typer.echo("")
    typer.echo(f"{ok_count}/{len(ids)} 个模型可用")
