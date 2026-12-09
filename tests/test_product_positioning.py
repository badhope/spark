"""Public positioning and built-in MCP coverage must not regress."""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

PUBLIC_SURFACES = [
    "README.md",
    "README_zh.md",
    "pyproject.toml",
    "mkdocs.yml",
    "docs/index.md",
    "docs/en/README.md",
    "docs/ARCHITECTURE.md",
    "docs/en/ARCHITECTURE.md",
    "docs/REMAINING.md",
    "src/spark/desktop.py",
    "src/spark/a2a_server.py",
    "src/spark/__init__.py",
    "web/src/i18n.ts",
    "scripts/build_promo.py",
    "bucket/spark.json",
    "bandit.yaml",
    "SECURITY.md",
    "CLAUDE.md",
]

OLD_POSITIVE_PHRASES = [
    "Local-first AI coding agent",
    "local-first AI coding agent",
    "本地优先的 AI 编程",
    "本地优先编码 Agent",
    "Local-first coding agent",
    "本地优先的 AI 编码助手",
    "AI 编程与办公工作台",
    "AI coding and office workbench",
    "AI 编码与办公工作台",
]


def test_public_surfaces_do_not_use_retired_positioning() -> None:
    offenders = []
    for rel in PUBLIC_SURFACES:
        text = (ROOT / rel).read_text(encoding="utf-8")
        for phrase in OLD_POSITIVE_PHRASES:
            if phrase in text:
                offenders.append(f"{rel}: {phrase}")
    assert not offenders, offenders


def test_canonical_positioning_exists_and_names_the_three_pillars() -> None:
    text = (ROOT / "docs/PRODUCT_POSITIONING.md").read_text(encoding="utf-8")
    assert "浏览器原生、跨平台、源码可见、可扩展" in text
    assert "AI 编程应用" in text
    assert "不是“本地优先”产品" in text
    assert "不是通用办公套件" in text
    assert "全浏览器能力接入层" in text


def test_mvp_settings_surface_stays_core_only() -> None:
    """MCP, memory and knowledge are v2.0 surfaces; other 0.x tabs stay out."""
    text = (ROOT / "web/src/components/SettingsModal.tsx").read_text(encoding="utf-8")
    assert 'tab === "mcp"' in text
    assert 'tab === "memory"' in text
    assert 'tab === "knowledge"' in text
    assert 'tab === "hooks"' in text
    for tab in ("skills", "prompts", "plugins", "wiki", "project", "automations", "remote", "queue", "debug"):
        assert f'tab === "{tab}"' not in text
    for field in ("queue_daily_limit", "queue_workers", "goal_auto_turns"):
        assert field not in text
    assert "agent.globalAuto" in text
    assert "advanced.approvalProfiles" not in text


def test_onboarding_copy_matches_default_auto_approve() -> None:
    text = (ROOT / "web/src/i18n.ts").read_text(encoding="utf-8")
    assert "默认 suggest" not in text
    assert "Default suggest" not in text
    assert "默认全局自动通过" in text
    assert "Global auto-approve is on by default" in text


def test_mvp_workbench_surface_has_terminal_and_browser_slices() -> None:
    """1.2 adds the terminal; 1.3 adds the browser viewport; 0.x panels stay out."""
    text = (ROOT / "web/src/components/RightPanel.tsx").read_text(encoding="utf-8")
    assert "TerminalPanel" in text
    assert "BrowserPanel" in text
    assert "ExecutionGraph" not in text
    assert "WorkbenchPanel" not in text
    for name in ("Terminal", "ExecutionGraph", "WorkbenchPanel"):
        assert not (ROOT / f"web/src/components/{name}.tsx").exists()
