"""Tests for control-plane artifact storage."""
from __future__ import annotations

from pathlib import Path

import pytest

from spark.control.artifacts import LocalArtifactStore


def test_local_artifact_store_round_trip(tmp_path: Path) -> None:
    store = LocalArtifactStore(tmp_path / "artifacts")
    key = store.put("reports/a.txt", b"hello")
    assert key == "reports/a.txt"
    assert store.get(key) == b"hello"
    assert store.list("reports/") == ["reports/a.txt"]
    assert store.delete(key) is True
    assert store.delete(key) is False


@pytest.mark.parametrize("bad", ["../escape.txt", "/absolute.txt", "a/../../escape.txt"])
def test_local_artifact_store_rejects_path_escape(tmp_path: Path, bad: str) -> None:
    store = LocalArtifactStore(tmp_path / "artifacts")
    with pytest.raises(ValueError):
        store.put(bad, b"x")
