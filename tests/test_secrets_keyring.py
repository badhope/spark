"""API Key 托管：钥匙串可用时写引用，不可用时回退明文（0600 仍由 writer 保证）。"""

from __future__ import annotations

import sys
import types

import pytest

from spark import secrets
from spark.platform.config.loader import load_config
from spark.platform.config.writer import save_config


class _Backend:
    def __init__(self) -> None:
        self.store: dict[tuple[str, str], str] = {}

    def set_password(self, service: str, slot: str, value: str) -> None:
        self.store[(service, slot)] = value

    def get_password(self, service: str, slot: str) -> str | None:
        return self.store.get((service, slot))


@pytest.fixture
def fake_keyring(monkeypatch):
    backend = _Backend()

    pkg = types.ModuleType("keyring")
    pkg.get_keyring = lambda: backend  # type: ignore[attr-defined]
    pkg.set_password = backend.set_password  # type: ignore[attr-defined]
    pkg.get_password = backend.get_password  # type: ignore[attr-defined]
    backends = types.ModuleType("keyring.backends")
    fail = types.ModuleType("keyring.backends.fail")

    class FailKeyring:
        pass

    fail.Keyring = FailKeyring  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "keyring", pkg)
    monkeypatch.setitem(sys.modules, "keyring.backends", backends)
    monkeypatch.setitem(sys.modules, "keyring.backends.fail", fail)
    monkeypatch.setenv("SPARK_SECRET_STORE", "keyring")
    return backend


def test_protect_and_resolve_round_trip(fake_keyring):
    marker = secrets.protect("sk-real", "provider:default")
    assert marker == "keyring://spark/provider:default"
    assert fake_keyring.store[("spark", "provider:default")] == "sk-real"
    assert secrets.resolve(marker) == "sk-real"


def test_file_mode_keeps_plaintext(monkeypatch):
    monkeypatch.setenv("SPARK_SECRET_STORE", "file")
    assert secrets.protect("sk-real", "provider:default") == "sk-real"
    assert secrets.resolve("plain") == "plain"


def test_marker_without_backend_resolves_empty(monkeypatch):
    monkeypatch.setenv("SPARK_SECRET_STORE", "file")
    assert secrets.resolve("keyring://spark/provider:default") == ""


def test_config_round_trip_uses_keyring(fake_keyring, tmp_path):
    cfg = load_config(config_path=tmp_path / "missing.toml", workdir=tmp_path)
    cfg.provider.api_key = "sk-provider"
    cfg.provider.api_keys = ["sk-pool-a", "sk-pool-b"]
    cfg.memory.embedding_api_key = "sk-embed"
    path = tmp_path / "config.toml"
    save_config(cfg, path)

    text = path.read_text(encoding="utf-8")
    assert "sk-provider" not in text
    assert "keyring://spark/provider:default" in text

    loaded = load_config(config_path=path, workdir=tmp_path)
    # active profile 可能覆盖 provider；这里没有 profile，直接断言 provider。
    assert loaded.provider.api_key == "sk-provider"
    assert loaded.provider.api_keys == ["sk-pool-a", "sk-pool-b"]
    assert loaded.memory.embedding_api_key == "sk-embed"


def test_config_round_trip_without_keyring_stays_plaintext(tmp_path, monkeypatch):
    monkeypatch.setenv("SPARK_SECRET_STORE", "file")
    cfg = load_config(config_path=tmp_path / "missing.toml", workdir=tmp_path)
    cfg.provider.api_key = "sk-provider"
    path = tmp_path / "config.toml"
    save_config(cfg, path)

    assert "sk-provider" in path.read_text(encoding="utf-8")
    loaded = load_config(config_path=path, workdir=tmp_path)
    assert loaded.provider.api_key == "sk-provider"
