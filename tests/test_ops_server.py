"""Host ops gateway: archive and URL validation without touching the host."""
from __future__ import annotations

import importlib.util
import io
import tarfile
from pathlib import Path

import pytest

MODULE_PATH = Path(__file__).resolve().parents[1] / "deploy" / "ops" / "ops_server.py"


@pytest.fixture()
def ops():
    spec = importlib.util.spec_from_file_location("spark_ops_server", MODULE_PATH)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _archive(path: Path, members: dict[str, bytes]) -> Path:
    with tarfile.open(path, "w:gz") as tar:
        for name, content in members.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(content)
            tar.addfile(info, fileobj=io.BytesIO(content))
    return path


def test_source_url_only_allows_configured_https_host(ops) -> None:
    assert ops._validate_source_url("https://aka.doubaocdn.com/s/abc")
    for bad in (
        "http://aka.doubaocdn.com/s/abc",
        "https://evil.example/s/abc",
        "file:///tmp/source.tgz",
    ):
        with pytest.raises(ValueError):
            ops._validate_source_url(bad)


def test_tar_with_src_is_accepted(ops, tmp_path: Path) -> None:
    archive = _archive(tmp_path / "source.tgz", {"src/app.py": b"print(1)\n"})
    extracted = ops._validate_tar(archive)
    assert (extracted / "src" / "app.py").read_text() == "print(1)\n"


def test_tar_traversal_is_rejected(ops, tmp_path: Path) -> None:
    archive = _archive(tmp_path / "source.tgz", {"src/ok.py": b"ok\n", "../evil.py": b"evil\n"})
    with pytest.raises(ValueError, match="unsafe archive member"):
        ops._validate_tar(archive)


def test_tar_without_src_is_rejected(ops, tmp_path: Path) -> None:
    archive = _archive(tmp_path / "source.tgz", {"web/index.html": b"<html/>"})
    with pytest.raises(ValueError, match="does not contain src"):
        ops._validate_tar(archive)
