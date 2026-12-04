"""Regression guard for the first W1 extraction: relay commands live in transport."""

from __future__ import annotations

from typer.testing import CliRunner

from spark.cli import app
from spark.transport.cli.commands.relay import relay_app


def test_relay_app_is_reexported_from_cli() -> None:
    assert app is not None
    assert relay_app is not None


def test_relay_commands_remain_registered() -> None:
    runner = CliRunner()
    for args in (["relay", "--help"], ["relay", "serve", "--help"], ["relay", "call", "--help"]):
        result = runner.invoke(app, args)
        assert result.exit_code == 0, result.output
