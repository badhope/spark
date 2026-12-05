"""CLI command group: pull-request context (read-only except publish)."""

from __future__ import annotations

from pathlib import Path

import typer

from spark.errors import SparkError

pr_app = typer.Typer(help="Pull Request 上下文（GitHub/GitCode/Gitee；除 publish/create 外只读）")


def _pr_repo(repo: str, workdir: Path):
    from spark.pr import RepoRef, find_repo, parse_remote

    if repo:
        # Accept platform-qualified overrides such as
        # ``gitcode.com/acme/spark`` and ``gitee.com/acme/spark``.
        parsed = parse_remote(repo)
        if parsed is not None:
            return parsed
        owner, _, name = repo.partition("/")
        if not owner or not name:
            typer.echo("--repo 需要 owner/name 或 host/owner/name 格式", err=True)
            raise typer.Exit(2)
        return RepoRef(owner, name)
    return find_repo(workdir.resolve())


def _pr_client(repo, *, token: str = ""):
    from spark.pr import GitHubClient

    return GitHubClient(repo, token or None)


@pr_app.command("status", help="查看 PR 平台、仓库和 token 配置状态")
def pr_status_cmd(
    workdir: Path = typer.Option(Path("."), "--workdir"),
    repo: str = typer.Option("", "--repo", help="owner/name 或 host/owner/name"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    import json

    from spark.pr import token_env_names, token_source

    try:
        ref = _pr_repo(repo, workdir)
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    source = token_source(ref.forge)
    if source:
        token_state = f"已配置（{source}）"
    else:
        token_state = "未配置"
    if json_output:
        typer.echo(
            json.dumps(
                {
                    "forge": ref.forge,
                    "repo": ref.slug,
                    "token_configured": bool(source),
                    "token_source": source,
                    "env_names": list(token_env_names(ref.forge)),
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return
    typer.echo(f"平台: {ref.forge}")
    typer.echo(f"仓库: {ref.slug}")
    typer.echo(f"Token: {token_state}")
    if not source:
        typer.echo("\n未配置 token 仍可读公开仓库，但会受未认证速率限制（60 次/小时）。")
        typer.echo("推荐在本机保存（仅当前用户可读，权限 600）：")
        typer.echo(f"  spark pr token {ref.forge}")
        typer.echo("或临时使用环境变量：")
        typer.echo("  export " + token_env_names(ref.forge)[0] + "=<token>")
        typer.echo("\nGitHub 读取需要 repo 权限；发布 review 需要 Pull requests: write。")


@pr_app.command("token", help="交互式保存 PR token 到本机（不写入 shell 历史）")
def pr_token_cmd(
    forge: str = typer.Argument("github", help="github / gitcode / gitee"),
    clear: bool = typer.Option(False, "--clear", help="删除已保存的 token"),
) -> None:
    from spark.pr import (
        TOKEN_ENVS,
        clear_stored_token,
        set_stored_token,
        token_env_names,
    )

    if forge not in TOKEN_ENVS:
        typer.echo(f"不支持的平台: {forge}（可选 github / gitcode / gitee）", err=True)
        raise typer.Exit(2)
    if clear:
        removed = clear_stored_token(forge)
        typer.echo("已删除本地 token。" if removed else "本地没有保存该平台的 token。")
        return
    token = typer.prompt(f"{forge} token", hide_input=True).strip()
    if not token:
        typer.echo("token 不能为空", err=True)
        raise typer.Exit(2)
    path = set_stored_token(forge, token)
    typer.echo(f"已保存到 {path}（权限 600）。环境变量 {token_env_names(forge)[0]} 优先级更高。")
    typer.echo("运行 spark pr status --repo <owner/name> 检查配置。")


@pr_app.command("view", help="查看 PR 标题、文件、diff、评论和 CI 状态")
def pr_view_cmd(
    number: int = typer.Argument(..., help="PR 编号"),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    repo: str = typer.Option("", "--repo", help="owner/name，默认读取 origin"),
    max_diff: int = typer.Option(20000, "--max-diff"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    import json

    from spark.pr import build_context, format_context

    try:
        ref = _pr_repo(repo, workdir)
        client = _pr_client(ref)
        try:
            context = build_context(client, number, max_diff_chars=max_diff)
        finally:
            client.close()
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    if json_output:
        typer.echo(json.dumps(context, ensure_ascii=False, indent=2))
    else:
        typer.echo(format_context(context))


@pr_app.command("diff", help="只输出 PR 的 unified diff")
def pr_diff_cmd(
    number: int = typer.Argument(...),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    repo: str = typer.Option("", "--repo"),
) -> None:
    try:
        ref = _pr_repo(repo, workdir)
        client = _pr_client(ref)
        try:
            typer.echo(client.diff(number))
        finally:
            client.close()
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc


@pr_app.command("review", help="生成结构化 review brief（风险、测试缺口、CI 清单）")
def pr_review_cmd(
    number: int = typer.Argument(...),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    repo: str = typer.Option("", "--repo"),
    max_diff: int = typer.Option(20000, "--max-diff"),
    json_output: bool = typer.Option(False, "--json"),
    include_diff: bool = typer.Option(False, "--diff", help="同时打印完整 PR 上下文"),
) -> None:
    import json

    from spark.pr import build_context, format_context, format_review, review_brief

    try:
        ref = _pr_repo(repo, workdir)
        client = _pr_client(ref)
        try:
            context = build_context(client, number, max_diff_chars=max_diff)
        finally:
            client.close()
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    brief = review_brief(context)
    if json_output:
        typer.echo(json.dumps({"review": brief, "context": context}, ensure_ascii=False, indent=2))
        return
    typer.echo(format_review(context, brief))
    if include_diff:
        typer.echo("\n" + format_context(context))


@pr_app.command("publish", help="发布 PR review 评论（必须 --confirm，写操作）")
def pr_publish_cmd(
    number: int = typer.Argument(...),
    body_file: Path = typer.Option(..., "--body-file", help="review Markdown 文件"),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    repo: str = typer.Option("", "--repo"),
    event: str = typer.Option("COMMENT", "--event", help="COMMENT/REQUEST_CHANGES/APPROVE"),
    confirm: bool = typer.Option(False, "--confirm", help="显式确认发布到远端"),
) -> None:
    from spark.pr import post_review

    try:
        body = body_file.read_text(encoding="utf-8").strip()
    except OSError as exc:
        typer.echo(f"读取 review 文件失败: {exc}", err=True)
        raise typer.Exit(2) from exc
    if not body:
        typer.echo("review 文件为空", err=True)
        raise typer.Exit(2)
    if not confirm:
        typer.echo("预览（未发布）：\n")
        typer.echo(body[:2000])
        typer.echo("\n加上 --confirm 才会发布到 PR。", err=True)
        raise typer.Exit(2)
    try:
        ref = _pr_repo(repo, workdir)
        client = _pr_client(ref)
        try:
            result = post_review(client, number, body, event=event)
        finally:
            client.close()
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    typer.echo(f"已发布 review: {result.get('html_url') or result.get('id') or 'ok'}")


@pr_app.command("create", help="创建 PR（必须 --confirm，写操作）")
def pr_create_cmd(
    head: str = typer.Option(..., "--head", help="已推送到远端的源分支"),
    title: str = typer.Option(..., "--title", help="PR 标题"),
    base: str = typer.Option("", "--base", help="目标分支；留空读取平台默认分支"),
    body_file: Path | None = typer.Option(None, "--body-file", help="PR 正文 Markdown 文件"),
    draft: bool = typer.Option(False, "--draft", help="草稿 PR（仅 GitHub）"),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    repo: str = typer.Option("", "--repo"),
    confirm: bool = typer.Option(False, "--confirm", help="显式确认创建到远端"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    import json

    from spark.pr import create_pull_request

    body = ""
    if body_file is not None:
        try:
            body = body_file.read_text(encoding="utf-8").strip()
        except OSError as exc:
            typer.echo(f"读取 PR 正文失败: {exc}", err=True)
            raise typer.Exit(2) from exc
    payload = {
        "head": head.strip(),
        "base": base.strip() or "<平台默认分支>",
        "title": title.strip(),
        "body": body,
        "draft": draft,
    }
    if not confirm:
        typer.echo("预览（未创建）：")
        typer.echo(json.dumps(payload, ensure_ascii=False, indent=2))
        typer.echo("\n加上 --confirm 才会创建 PR。", err=True)
        raise typer.Exit(2)
    try:
        ref = _pr_repo(repo, workdir)
        client = _pr_client(ref)
        try:
            target = base.strip() or client.default_branch()
            result = create_pull_request(
                client,
                head=head,
                base=target,
                title=title,
                body=body,
                draft=draft,
            )
        finally:
            client.close()
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    if json_output:
        typer.echo(json.dumps(result, ensure_ascii=False, indent=2))
        return
    typer.echo(f"已创建 PR: {result.get('html_url') or result.get('number') or 'ok'}")


@pr_app.command("checks", help="输出 PR 的 CI 检查")
def pr_checks_cmd(
    number: int = typer.Argument(...),
    workdir: Path = typer.Option(Path("."), "--workdir"),
    repo: str = typer.Option("", "--repo"),
    json_output: bool = typer.Option(False, "--json"),
) -> None:
    import json

    try:
        ref = _pr_repo(repo, workdir)
        client = _pr_client(ref)
        try:
            checks = client.checks(number)
        finally:
            client.close()
    except SparkError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    if json_output:
        typer.echo(json.dumps(checks, ensure_ascii=False, indent=2))
        return
    for row in checks.get("check_runs") or []:
        typer.echo(f"{row.get('conclusion') or row.get('status')}\t{row.get('name')}")
    for row in checks.get("statuses") or []:
        typer.echo(f"{row.get('state')}\t{row.get('context')}")


__all__ = ["pr_app"]
