"""CLI command: cross-language symbol graph."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import typer


def symbols_cmd(
    symbol: str = typer.Argument("", help="符号名；留空或 --mode list 时列出符号"),
    workdir: Path = typer.Option(Path("."), "--workdir", help="仓库根目录"),
    mode: str = typer.Option(
        "impact",
        "--mode",
        help="impact / callers / callees / list",
    ),
    depth: int = typer.Option(2, "--depth", min=1, max=4, help="调用链深度"),
    max_files: int = typer.Option(400, "--max-files", min=1, max=2000),
    as_json: bool = typer.Option(False, "--json", help="输出 JSON"),
) -> None:
    """Query the syntax-level cross-language call graph.

    The graph is name-based and bounded; an unresolved name is reported as
    unresolved, never as "no callers".  It is an impact-estimation aid, not a
    replacement for a language server.
    """
    import json as _json

    from spark.symbol_graph import build_symbol_graph, format_graph_report

    act = mode.strip().lower()
    if act not in {"impact", "callers", "callees", "list"}:
        typer.echo("mode 只支持 impact / callers / callees / list", err=True)
        raise typer.Exit(1)
    graph = build_symbol_graph(workdir, max_files=max_files)
    if act == "list" or not symbol.strip():
        symbols = sorted(graph.symbols, key=lambda s: (s.path, s.line, s.name))
        if as_json:
            typer.echo(_json.dumps(graph.to_dict(), ensure_ascii=False, indent=2))
            return
        typer.echo(
            f"files={graph.scanned_files} symbols={len(graph.symbols)} calls={len(graph.calls)}"
        )
        for item in symbols[:300]:
            typer.echo(f"{item.path}:{item.line}	{item.kind}	{item.qualname}")
        if len(symbols) > 300:
            typer.echo(f"... {len(symbols) - 300} more")
        return
    if act == "impact":
        if as_json:
            typer.echo(
                _json.dumps(graph.impact(symbol, depth=depth), ensure_ascii=False, indent=2)
            )
        else:
            typer.echo(format_graph_report(graph, symbol, depth=depth))
        return
    data: list[dict[str, Any]] = (
        graph.callers(symbol, depth=depth)
        if act == "callers"
        else graph.callees(symbol, depth=depth)
    )
    if as_json:
        typer.echo(_json.dumps(data, ensure_ascii=False, indent=2))
        return
    typer.echo(f"{act}: {symbol}  ({len(data)} results, depth {depth})")
    for entry in data:
        if act == "callers":
            target = f"{entry['callee_path']}:{entry['callee_line']}" if entry.get("callee_path") else "unresolved"
            typer.echo(
                f"  {entry['path']}:{entry['line']}  {entry['symbol']} -> {target}  [{entry['confidence']}]"
            )
        else:
            target = f"{entry['path']}:{entry['line']}" if entry.get("path") else "unresolved"
            typer.echo(f"  {target}  {entry['symbol']}  [{entry['confidence']}]")



def register(app: typer.Typer) -> None:
    app.command(
        "symbols",
        help="跨语言符号图：定义、调用者、被调用者、影响面（Python/TS/TSX/JS/Go/Rust）",
    )(symbols_cmd)


__all__ = ["symbols_cmd", "register"]
