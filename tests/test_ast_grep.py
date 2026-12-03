from __future__ import annotations

import json
import os
import stat
from pathlib import Path

import pytest

from spark.sandbox import WorkdirSandbox
from spark.tools.astgrep import AstGrepArgs, ast_grep_tool


def _sandbox(tmp_path: Path) -> WorkdirSandbox:
    from spark.config import SparkConfig

    return WorkdirSandbox(tmp_path, SparkConfig())


def test_missing_binary_returns_install_hint(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PATH", str(tmp_path / "empty-bin"))
    (tmp_path / "empty-bin").mkdir()
    result = ast_grep_tool(_sandbox(tmp_path), AstGrepArgs(pattern="$A", lang="python"))
    assert result.ok is False
    assert "npm install" in result.payload["error"]


def test_parses_json_stream_and_relativizes_paths(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "ast-grep"
    fake.write_text(
        "#!/bin/sh\n/bin/cat <<'EOF'\n"
        + json.dumps(
            {
                "file": str(tmp_path / "src" / "app.py"),
                "range": {"start": {"line": 4, "column": 2}, "end": {"line": 4, "column": 9}},
                "lines": "return foo(x)",
                "metaVariables": {"single": {"F": {"text": "foo"}}},
            }
        )
        + "\nEOF\n"
    )
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", str(bin_dir))
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("def f():\n    return foo(x)\n")

    result = ast_grep_tool(
        _sandbox(tmp_path), AstGrepArgs(pattern="$F($$$ARGS)", lang="python", path="src")
    )
    assert result.ok is True
    assert result.payload["count"] == 1
    match = result.payload["matches"][0]
    assert match["file"] == os.path.join("src", "app.py")
    assert match["line"] == 5
    assert match["column"] == 3
    assert "foo" in match["text"]


def test_no_matches_is_success(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bin_dir = tmp_path / "bin-empty"
    bin_dir.mkdir()
    fake = bin_dir / "ast-grep"
    fake.write_text("#!/bin/sh\nexit 1\n")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", str(bin_dir))
    result = ast_grep_tool(_sandbox(tmp_path), AstGrepArgs(pattern="$A", lang="python"))
    assert result.ok is True
    assert result.payload["count"] == 0


def test_path_escape_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake = bin_dir / "ast-grep"
    fake.write_text("#!/bin/sh\nexit 0\n")
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    monkeypatch.setenv("PATH", str(bin_dir))
    result = ast_grep_tool(
        _sandbox(tmp_path), AstGrepArgs(pattern="$A", lang="python", path="../outside")
    )
    assert result.ok is False
