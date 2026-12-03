from __future__ import annotations

import json
from pathlib import Path

from spark import cli, code_intel


def _fake_which(found: dict[str, str]):
    return lambda name: found.get(name)


def test_all_external_checks_missing_still_reports_native(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setattr(code_intel, "_which", _fake_which({}))
    result = code_intel.diagnose_code_intel(tmp_path)
    assert result["ok"] is False
    checks = {item["name"]: item for item in result["checks"]}
    assert checks["native-symbols"]["ok"] is True
    assert checks["ast-grep"]["ok"] is False
    assert checks["serena"]["ok"] is False
    assert checks["repomix"]["ok"] is False
    assert any("ast-grep" in hint for hint in result["advice"])


def test_go_project_requires_gopls(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "go.mod").write_text("module example.com/x\n", encoding="utf-8")
    monkeypatch.setattr(
        code_intel, "_which", _fake_which({"uvx": "/bin/uvx", "git": "/bin/git"})
    )
    result = code_intel.diagnose_code_intel(tmp_path)
    checks = {item["name"]: item for item in result["checks"]}
    assert result["languages"][0]["language"] == "go"
    assert checks["lsp-go"]["ok"] is False
    assert "gopls" in checks["lsp-go"]["hint"]


def test_go_project_with_gopls_is_ready(tmp_path: Path, monkeypatch) -> None:
    (tmp_path / "go.mod").write_text("module example.com/x\n", encoding="utf-8")
    monkeypatch.setattr(
        code_intel,
        "_which",
        _fake_which({"uvx": "/bin/uvx", "git": "/bin/git", "gopls": "/bin/gopls"}),
    )
    result = code_intel.diagnose_code_intel(tmp_path)
    checks = {item["name"]: item for item in result["checks"]}
    assert result["ok"] is True
    assert checks["lsp-go"]["ok"] is True
    assert "未实际初始化" in checks["lsp-go"]["detail"]


def test_code_intel_cli_outputs_json(tmp_path: Path, monkeypatch) -> None:
    from typer.testing import CliRunner

    monkeypatch.setattr(code_intel, "_which", _fake_which({}))
    runner = CliRunner()
    result = runner.invoke(
        cli.app, ["code-intel", "--workdir", str(tmp_path), "--json"]
    )
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["workdir"] == str(tmp_path.resolve())
    assert payload["checks"][0]["name"] == "native-symbols"
