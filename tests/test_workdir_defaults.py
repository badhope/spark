from __future__ import annotations

from pathlib import Path

import pytest

from spark import cli


def _make_spark_checkout(root: Path) -> Path:
    (root / "src" / "spark").mkdir(parents=True)
    (root / "src" / "spark" / "__init__.py").write_text("", encoding="utf-8")
    (root / "pyproject.toml").write_text(
        '[project]\nname = "spark-agent"\nversion = "1.1.0"\n',
        encoding="utf-8",
    )
    return root


def test_source_checkout_redirects_to_spark_projects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout = _make_spark_checkout(tmp_path / "spark")
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: home)
    monkeypatch.chdir(checkout)
    monkeypatch.delenv("SPARK_WORKDIR", raising=False)

    workdir, notice = cli._resolve_app_workdir(None)

    assert workdir == (home / "SparkProjects").resolve()
    assert workdir.is_dir()
    assert notice and "源码" in notice


def test_explicit_workdir_wins_even_inside_checkout(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout = _make_spark_checkout(tmp_path / "spark")
    monkeypatch.chdir(checkout)

    workdir, notice = cli._resolve_app_workdir(checkout)

    assert workdir == checkout.resolve()
    assert notice is None


def test_spark_workdir_env_is_honoured(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "my-project"
    target.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SPARK_WORKDIR", str(target))

    workdir, notice = cli._resolve_app_workdir(None)

    assert workdir == target.resolve()
    assert notice is None


def test_user_project_keeps_cwd(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.chdir(tmp_path)

    workdir, notice = cli._resolve_app_workdir(None)

    assert workdir == tmp_path.resolve()
    assert notice is None
