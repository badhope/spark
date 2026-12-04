"""CLI command groups: approval profiles and model profiles."""

from __future__ import annotations

from pathlib import Path

import typer


def _read_config(config: Path | None):
    from spark.cli import read_config

    return read_config(config, Path(".").resolve())


def _save_config(cfg, config: Path | None):
    from spark.cli import save_config

    return save_config(cfg, config)


def _activate_model_profile(cfg, profile) -> None:
    from spark.cli import activate_model_profile

    activate_model_profile(cfg, profile)


profile_app = typer.Typer(help="审批/行为档案（H4）——approval+工具白名单+system prompt 组合")


@profile_app.command("list")
def profile_list_cmd(
    config: Path | None = typer.Option(None, "--config"),
) -> None:
    """列出全部审批档案，标记当前激活项。"""
    cfg = _read_config(config)
    if not cfg.approval_profiles:
        typer.echo(
            "（尚无档案——在 config.toml 添加 [[approval_profiles]]，"
            "字段：id/name/approval/tools/system_prompt/model_profile_id）"
        )
        return
    for p in cfg.approval_profiles:
        mark = "●" if p.id == cfg.active_approval_profile_id else " "
        tools = ",".join(p.tools) if p.tools else "all"
        typer.echo(
            f" {mark} {p.id:<18} {p.name:<16} {p.approval:<12} tools={tools}"
        )


@profile_app.command("use")
def profile_use_cmd(
    profile: str = typer.Argument(..., help="档案 id 或名称"),
    config: Path | None = typer.Option(None, "--config"),
) -> None:
    """激活一个审批档案（联动其 model_profile_id 指定的模型档案）。"""
    cfg = _read_config(config)
    if not cfg.approval_profiles:
        typer.echo("（尚无档案可切换）", err=True)
        raise typer.Exit(1)
    hit = next(
        (p for p in cfg.approval_profiles if p.id == profile or p.name == profile),
        None,
    )
    if hit is None:
        typer.echo(f"档案不存在: {profile}（用 `spark profile list` 查看）", err=True)
        raise typer.Exit(1)
    cfg.active_approval_profile_id = hit.id
    if hit.model_profile_id:
        mp = next(
            (m for m in cfg.model_profiles if m.id == hit.model_profile_id), None
        )
        if mp is not None:
            _activate_model_profile(cfg, mp)
    path = _save_config(cfg, config)
    typer.echo(
        f"● 档案已激活: {hit.name or hit.id} "
        f"(approval={hit.approval}, tools={'all' if not hit.tools else ','.join(hit.tools)})"
    )
    typer.echo(f"  配置已写入 {path}")


agent_app = typer.Typer(help="大脑档案管理——一键切换模型/供应商组合（P2：agent profiles）")


@agent_app.command("list")
def agent_list_cmd(
    config: Path | None = typer.Option(None, "--config"),
) -> None:
    """列出全部大脑档案，标记当前激活项。"""
    cfg = _read_config(config)
    if not cfg.model_profiles:
        typer.echo("（尚无档案——在 Web 设置中添加，或编辑 config.toml 的 [[model_profiles]]）")
        return
    for p in cfg.model_profiles:
        mark = "●" if p.id == cfg.active_profile_id else " "
        typer.echo(f" {mark} {p.id:<18} {p.name:<16} {p.provider:<12} {p.model}")


@agent_app.command("use")
def agent_use_cmd(
    profile: str = typer.Argument(..., help="档案 id 或名称"),
    config: Path | None = typer.Option(None, "--config"),
) -> None:
    """一键切换大脑（写回 active_profile_id 并持久化）。"""
    cfg = _read_config(config)
    if not cfg.model_profiles:
        typer.echo("（尚无档案可切换）", err=True)
        raise typer.Exit(1)
    hit = next(
        (p for p in cfg.model_profiles if p.id == profile or p.name == profile),
        None,
    )
    if hit is None:
        typer.echo(f"档案不存在: {profile}（用 `spark agent list` 查看）", err=True)
        raise typer.Exit(1)
    _activate_model_profile(cfg, hit)
    path = _save_config(cfg, config)
    typer.echo(f"● 大脑已切换: {hit.name or hit.id} ({hit.provider}/{hit.model})")
    typer.echo(f"  配置已写入 {path}")



__all__ = ["profile_app", "agent_app"]
