"""版本号一致性：源码树、打包元数据、各入口必须说同一个版本。

踩过的坑：`pyproject.toml` 改成 0.13.0 后，可编辑安装留下的
``spark_agent-0.12.0.dist-info`` 仍被 ``importlib.metadata`` 优先读到，
于是 ``spark --version`` 报 0.12.0 —— 发布产物与源码不一致，而且没有任何门禁发现。
"""
from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _pyproject_version() -> str:
    with (ROOT / "pyproject.toml").open("rb") as fh:
        return str(tomllib.load(fh)["project"]["version"])


def test_package_version_matches_pyproject() -> None:
    from spark import __version__

    assert __version__ == _pyproject_version()


def test_package_version_file_matches_pyproject() -> None:
    version = _pyproject_version()
    shipped = (ROOT / "src" / "spark" / "VERSION").read_text(encoding="utf-8").strip()
    assert shipped == version, "src/spark/VERSION must match pyproject version"


def test_changelog_has_an_entry_for_the_current_version() -> None:
    version = _pyproject_version()
    changelog = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert re.search(rf"^## \[{re.escape(version)}\]", changelog, re.M), (
        f"CHANGELOG.md has no '## [{version}]' section"
    )


def test_mcp_server_reports_the_same_version(tmp_path: Path) -> None:
    from spark import __version__
    from spark.config import SparkConfig
    from spark.mcp_expose import build_mcp_server

    cfg = SparkConfig()
    cfg.provider.name = "mock"
    server = build_mcp_server(str(tmp_path), cfg)
    assert server._mcp_server.version == __version__


def test_cli_reports_source_version_not_stale_metadata(monkeypatch) -> None:
    """旧的 editable 安装元数据不能盖过源码版本（曾把 1.5.9 报成 1.5.0）。"""
    from importlib.metadata import PackageNotFoundError

    import spark.transport.cli.commands._shared as shared

    def fake_version(name: str) -> str:
        if name == "spark-agent":
            return "1.5.0"
        raise PackageNotFoundError(name)

    monkeypatch.setattr("importlib.metadata.version", fake_version)
    expected = _pyproject_version()
    assert shared.installed_version() == expected


def test_readmes_advertise_the_current_version_and_verification_record() -> None:
    """对外 README 的版本徽标和验收链接不能落后于 pyproject。"""
    version = _pyproject_version()
    for name in ("README.md", "README_zh.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert f"badge/version-{version}-" in text, f"{name} version badge is stale"
        assert f"VERIFICATION-{version}.md" in text, f"{name} links to a stale verification record"
    assert (ROOT / "docs" / "mvp" / f"VERIFICATION-{version}.md").exists()
