from __future__ import annotations


def test_tui_launch_path_has_asyncio_in_scope() -> None:
    """TUI 启动时会 ``asyncio.run(_boot_mcp(...))``。

    1.5.10 的全仓审计发现 ``cli.py`` 全文件没有 ``import asyncio``：任何走
    TUI 的启动路径都会在 MCP 启动那一行抛 NameError。这里同时锁住"代码里
    用到了这个名字"和"模块里确实导入过它"，只改一处就红。
    """
    import spark.cli as cli

    assert "asyncio" in cli._launch_tui.__code__.co_names
    assert getattr(cli, "asyncio", None) is not None
