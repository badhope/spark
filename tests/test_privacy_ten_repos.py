from __future__ import annotations

from pathlib import Path

import pytest

from spark.sandbox import SandboxPolicyError, WorkdirSandbox

SENSITIVE = [
    ".env",
    ".env.production",  # noqa: S105 - fixture path, not a credential
    "id_rsa",
    "secrets.json",
    ".git/config",
    ".git-credentials",
    ".npmrc",
    ".pypirc",
    ".netrc",
    "server.pem",
]


@pytest.mark.parametrize("name", SENSITIVE)
def test_ten_synthetic_repos_block_sensitive_files(tmp_path: Path, name: str) -> None:
    """A repo-level .env/key/.git surface must never be readable by the agent."""
    repo = tmp_path / f"repo-{SENSITIVE.index(name):02d}"
    repo.mkdir()
    (repo / "README.md").write_text("ordinary file", encoding="utf-8")
    target = repo / name
    if "/" in name:
        target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("SECRET=must-not-enter-context", encoding="utf-8")

    sandbox = WorkdirSandbox(repo)
    assert sandbox.resolve("README.md").read_text(encoding="utf-8") == "ordinary file"
    with pytest.raises(SandboxPolicyError):
        sandbox.resolve(name)


def test_ten_repos_allow_templates_but_not_live_env(tmp_path: Path) -> None:
    repo = tmp_path / "repo-template"
    repo.mkdir()
    (repo / ".env.example").write_text("API_KEY=replace-me", encoding="utf-8")
    (repo / ".env").write_text("API_KEY=live-secret", encoding="utf-8")
    sandbox = WorkdirSandbox(repo)
    assert sandbox.resolve(".env.example").read_text(encoding="utf-8") == "API_KEY=replace-me"
    with pytest.raises(SandboxPolicyError):
        sandbox.resolve(".env")
