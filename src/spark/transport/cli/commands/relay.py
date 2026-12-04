"""CLI command group: outbound HTTP relay."""

from __future__ import annotations

from pathlib import Path

import typer

relay_app = typer.Typer(help="出站 HTTP 中继：让远端调用本机 Spark Web，不开放入站端口")


@relay_app.command("serve", help="运行中继服务（明文 HTTP，生产请置于 TLS 反向代理后）")
def relay_serve_cmd(
    host: str = typer.Option("127.0.0.1", "--host"),
    port: int = typer.Option(8788, "--port"),
    channel: str = typer.Option(
        "",
        "--channel",
        help="把该频道的 Spark Web 挂到 relay 根路径；与 relay connect 的 channel 一致",
    ),
    key: str = typer.Option(
        "",
        "--key",
        envvar="SPARK_RELAY_KEY",
        help="频道密钥；只存在 relay 与 agent 两端，不下发给浏览器",
    ),
) -> None:
    from spark.relay import RelayError, serve_relay

    if host not in {"127.0.0.1", "localhost", "::1"}:
        typer.echo("警告：中继是明文 HTTP，请只监听内网或置于 TLS 反向代理后。", err=True)
    if channel and not key:
        typer.echo("使用 --channel 时必须同时提供 --key（或 SPARK_RELAY_KEY）", err=True)
        raise typer.Exit(2)
    typer.echo(f"Relay listening on http://{host}:{port}")
    if channel:
        typer.echo(f"✦ Web 入口 →  http://{host}:{port}/  (channel={channel})")
    try:
        serve_relay(
            host,
            port,
            web_channel=channel,
            web_key=key if channel else "",
        )
    except RelayError as exc:
        typer.echo(f"Relay failed: {exc}", err=True)
        raise typer.Exit(2) from exc


@relay_app.command("connect", help="让本机 Spark 连出到中继，并把请求转发给本地 Web")
def relay_connect_cmd(
    relay: str = typer.Option(..., "--relay", help="中继地址，例如 https://relay.example.com"),
    channel: str = typer.Option(..., "--channel", help="频道 id"),
    key: str = typer.Option(..., "--key", envvar="SPARK_RELAY_KEY", help="频道密钥（建议用环境变量）"),
    upstream: str = typer.Option("http://127.0.0.1:8000", "--upstream", help="本地 Spark Web 地址"),
    token: str = typer.Option("", "--token", envvar="SPARK_WEB_TOKEN", help="本地 Spark Web 的配对设备 token（控制 token 会被拒绝）"),
    poll_wait: int = typer.Option(25, "--poll-wait", help="长轮询秒数，1-30"),
) -> None:
    from spark.relay import RelayAgent, RelayError

    agent = RelayAgent(
        relay,
        channel,
        key,
        upstream,
        token=token,
        poll_wait=poll_wait,
    )
    try:
        agent.register()
        typer.echo(f"Relay agent connected: {relay} channel={channel} upstream={upstream}")
        agent.run()
    except KeyboardInterrupt:
        typer.echo("\nRelay agent stopped.")
    except RelayError as exc:
        typer.echo(f"Relay agent failed: {exc}", err=True)
        raise typer.Exit(2) from exc
    finally:
        agent.close()


@relay_app.command("call", help="通过中继调用一次本机 Spark Web API")
def relay_call_cmd(
    relay: str = typer.Option(..., "--relay"),
    channel: str = typer.Option(..., "--channel"),
    key: str = typer.Option(..., "--key", envvar="SPARK_RELAY_KEY"),
    method: str = typer.Option("GET", "--method"),
    path: str = typer.Option("/api/status", "--path"),
    body_file: Path | None = typer.Option(None, "--body-file"),
    timeout: int = typer.Option(60, "--timeout"),
    stream: bool = typer.Option(False, "--stream", help="逐块读取 SSE/chunked 响应"),
) -> None:
    from spark.relay import RelayError, relay_call, relay_stream

    body = b""
    if body_file is not None:
        try:
            body = body_file.read_bytes()
        except OSError as exc:
            typer.echo(f"读取 body 文件失败: {exc}", err=True)
            raise typer.Exit(2) from exc
    if stream:
        try:
            with relay_stream(
                relay,
                channel,
                key,
                method=method,
                path=path,
                body=body,
                timeout=timeout,
            ) as response:
                typer.echo(f"HTTP {response.status_code}", err=True)
                for chunk in response.iter_raw():
                    typer.echo(chunk.decode("utf-8", errors="replace"), nl=False)
        except RelayError as exc:
            typer.echo(f"Relay call failed: {exc}", err=True)
            raise typer.Exit(2) from exc
        return
    try:
        result = relay_call(
            relay,
            channel,
            key,
            method=method,
            path=path,
            body=body,
            timeout=timeout,
        )
    except RelayError as exc:
        typer.echo(f"Relay call failed: {exc}", err=True)
        raise typer.Exit(2) from exc
    typer.echo(f"HTTP {result['status']}")
    text = result["body"].decode("utf-8", errors="replace")
    if text:
        typer.echo(text)
    if result["status"] >= 400:
        raise typer.Exit(1)



__all__ = ["relay_app", "relay_call_cmd", "relay_connect_cmd", "relay_serve_cmd"]
