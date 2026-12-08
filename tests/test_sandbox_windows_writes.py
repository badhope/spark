"""Windows 应用层写白名单：显式重定向/写命令目标不得逃出工作目录。"""

from __future__ import annotations

from pathlib import Path

import spark.sandbox as sandbox_mod
from spark.sandbox import WorkdirSandbox, shell_write_targets


def test_shell_write_targets_extracts_redirections_and_tee():
    targets = shell_write_targets("echo hi > out.txt && echo x >> 'logs/a b.log' && ls | tee report.md")
    assert "out.txt" in targets
    assert "logs/a b.log" in targets
    assert "report.md" in targets


def test_windows_shell_blocks_write_outside_workdir(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sandbox_mod, "IS_WINDOWS", True)
    box = WorkdirSandbox(tmp_path)
    assert box.check_shell("echo hi > out.txt", cwd=tmp_path) is None
    blocked = box.check_shell("echo hi > ../outside.txt", cwd=tmp_path)
    assert blocked and "outside workdir" in blocked


def test_windows_shell_blocks_absolute_tee(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sandbox_mod, "IS_WINDOWS", True)
    box = WorkdirSandbox(tmp_path)
    blocked = box.check_shell(f"echo hi | tee {tmp_path.parent / 'leak.txt'}", cwd=tmp_path)
    assert blocked and "outside workdir" in blocked


def test_windows_shell_ignores_null_redirect(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sandbox_mod, "IS_WINDOWS", True)
    box = WorkdirSandbox(tmp_path)
    assert box.check_shell("echo hi 2>/dev/null", cwd=tmp_path) is None


def test_non_windows_guard_is_not_applied(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(sandbox_mod, "IS_WINDOWS", False)
    box = WorkdirSandbox(tmp_path)
    # POSIX 的越界写交给 bwrap；应用层不额外误杀。
    assert box.check_shell("echo hi > ../outside.txt", cwd=tmp_path) is None
