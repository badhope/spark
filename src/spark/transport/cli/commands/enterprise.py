"""CLI command: enterprise control plane."""

from __future__ import annotations

import typer


def enterprise_cmd(
    host: str = typer.Option("127.0.0.1", "--host", help="绑定地址"),
    port: int = typer.Option(18800, "--port", help="监听端口"),
    reload: bool = typer.Option(False, "--reload", help="代码变更自动重载（开发用）"),
) -> None:
    """Run the FastAPI enterprise control plane (SQLite/dev auth by default)."""
    try:
        from spark.control.cli import serve
    except Exception as exc:  # pragma: no cover - enterprise extra missing
        typer.echo(
            "企业控制面依赖未安装：pip install 'spark-agent[enterprise]'",
            err=True,
        )
        raise typer.Exit(1) from exc
    serve(host=host, port=port, reload=reload)


def register(app: typer.Typer) -> None:
    app.command(
        "enterprise",
        help="启动企业控制面 API（/api/v1；默认仅回环 127.0.0.1:18800）",
    )(enterprise_cmd)


__all__ = ["enterprise_cmd", "register"]
