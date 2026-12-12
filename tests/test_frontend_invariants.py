"""Frontend source invariants that a headless screenshot pass already caught once.

These are cheap "won't regress silently" checks for bugs that TS cannot see and
that only appear at runtime in a real browser (React #310 white screen, hidden
buttons still occupying the mobile header).
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web" / "src"


def _read(rel: str) -> str:
    return (WEB / rel).read_text(encoding="utf-8")


def test_settings_hooks_come_before_the_cfg_early_return() -> None:
    """Hooks after `if (!cfg) return` change hook count → React #310 white screen."""
    src = _read("components/SettingsModal.tsx")
    early = src.find("if (!cfg) {")
    assert early != -1, "expected the loading early-return in SettingsModal"
    for hook in ("useState(() => notificationsEnabled())", "useState(() => notificationPermission())"):
        pos = src.find(hook)
        assert pos != -1, f"missing {hook}"
        assert pos < early, f"{hook} must be declared before the `if (!cfg)` early return"


def test_header_responsive_hiding_wraps_icon_buttons() -> None:
    """`hidden` on IconButton loses to its own `inline-flex` (Tailwind order)."""
    src = _read("components/Header.tsx")
    assert 'className="hidden sm:inline-flex"' in src or 'className="hidden md:inline-flex"' in src
    for line in src.splitlines():
        if "<IconButton" in line and "hidden " in line:
            raise AssertionError(f"responsive `hidden` must wrap IconButton, not be passed into it: {line.strip()}")


def test_shell_card_escapes_output() -> None:
    """`!cmd` output is rendered as text, never as HTML."""
    src = _read("components/MessageItem.tsx")
    start = src.find("const ShellMessage")
    assert start != -1
    body = src[start : src.find("export default function MessageItem", start)]
    assert "{shell.stdout}" in body
    assert "dangerouslySetInnerHTML" not in body


def test_composer_routes_bang_commands_to_shell() -> None:
    src = _read("components/Composer.tsx")
    assert 'input.startsWith("!")' in src
    assert "runShell(input.slice(1).trim())" in src


def test_share_command_is_in_the_palette() -> None:
    src = _read("components/CommandPalette.tsx")
    assert "downloadShareHtml" in src
    assert "void downloadShareHtml()" in src


def test_mvp_settings_save_does_not_resend_removed_surfaces() -> None:
    """Hidden 0.x settings must not be silently written back by the MVP save.

    1.4.0 把 MCP 设置页接回来了，`mcp_servers` 是当前保存面的一部分；
    队列/Goal/嵌入/Agents/沙箱旧开关仍是隐藏面，不能偷偷回写。
    """
    src = _read("components/SettingsModal.tsx")
    save = src[src.index("async function handleSave()"):src.index("async function handleTest()")]
    assert "mcp_servers" in save
    # 记忆 Tab 是已接回的保存面，embedding_api_key 不再是隐藏字段；其余仍未接回。
    for key in ("queue_daily_limit", "goal_auto_turns", "agents_md", "workdir_only"):
        assert key not in save


def test_settings_hooks_have_one_owner() -> None:
    """The independent /api/hooks page is the only hook editor.

    Security used to carry a second editor that saved the whole hooks array
    through /api/settings. Keeping both would let two pages write the same
    surface with different validation rules.
    """
    modal = _read("components/SettingsModal.tsx")
    hooks = _read("components/HooksSettings.tsx")
    hooks_api = _read("hooksApi.ts")
    assert "HooksSettings" in modal
    assert 'tab === "hooks"' in modal
    assert "hooks: hookRows" not in modal
    assert "HOOK_EVENTS" not in modal
    assert 'from "../hooksApi"' in hooks
    assert '"/api/hooks"' in hooks_api


def test_dev_proxy_keeps_backend_origin_for_csrf_guard() -> None:
    src = (ROOT / "web" / "vite.config.ts").read_text(encoding="utf-8")
    assert "const backendOrigin = new URL(backendTarget).origin" in src
    assert "req.headers.origin" in src
    assert "req.headers.host" in src
    assert "403" in src
    assert "proxyReq.setHeader('origin', backendOrigin)" in src


def test_model_page_has_profiles_without_local_catalog() -> None:
    """Model profiles are a first-class card section; local GGUF cards stay gone."""
    src = _read("components/SettingsModal.tsx")
    profiles = _read("components/ModelProfilesSection.tsx")
    assert "LocalModelsSection" not in src
    assert "ModelProfilesSection" in src
    assert "model.profiles" in profiles
    assert "成本与缓存" not in src
    assert "model.resilience" not in src


def test_mvp_settings_controls_reach_the_payload() -> None:
    """Only controls still visible in the six MVP pages may reach the payload."""
    src = _read("components/SettingsModal.tsx")
    save = src[src.index("async function handleSave()"):src.index("async function handleTest()")]
    for key in (
        "api_key_env",
        "auto_review",
        "network_access",
        "format_on_write",
        "protected_paths",
        "max_tool_rounds",
    ):
        assert f"{key}:" in save, f"{key} missing from the settings save payload"


def test_zh_and_en_dictionaries_stay_key_identical() -> None:
    """A key added to one language only renders as a raw `dotted.key` in the UI."""
    src = _read("i18n.ts")
    zh_block = src[src.index("  zh: {"): src.index("\n\n  en: {")]
    en_block = src[src.index("  en: {"):]
    keys = lambda block: set(re.findall(r'"([a-zA-Z][\w.]*)":', block))  # noqa: E731
    zh, en = keys(zh_block), keys(en_block)
    assert not zh - en, f"missing from en: {sorted(zh - en)}"
    assert not en - zh, f"missing from zh: {sorted(en - zh)}"


def test_every_t_call_resolves_to_a_real_key() -> None:
    """`t("some.key")` with a missing key renders the key itself, not a fallback."""
    # i18n.ts merges domain sub-dictionaries into zh/en at build time. Read all
    # i18n modules so a key added to a sub-dictionary is not reported missing.
    known: set[str] = set()
    for path in WEB.glob("i18n*.ts"):
        known.update(
            re.findall(r'"([a-zA-Z][\w.]*)":', path.read_text(encoding="utf-8"))
        )
    used: set[str] = set()
    for path in WEB.rglob("*.tsx"):
        for match in re.finditer(r'\bt\(\s*"([a-zA-Z][\w.]*)"', path.read_text(encoding="utf-8")):
            used.add(match.group(1))
    missing = used - known
    assert not missing, f"t() keys with no dictionary entry: {sorted(missing)}"


def test_shortcuts_help_reflects_user_bindings() -> None:
    """Hardcoded Ctrl+K broke as soon as Settings → Shortcuts allowed rebinding."""
    src = _read("components/ShortcutsHelp.tsx")
    assert "loadBindings()" in src
    assert "bindingSignature" in src
    # Rows must be derived from the binding map, not literal key lists.
    assert "ACTION_ROWS" in src
    for hardcoded in ('keys: ["Ctrl", "K"]', 'keys: ["Ctrl", "N"]', 'keys: ["Ctrl", "\\\\"]'):
        assert hardcoded not in src, f"shortcut row is hardcoded again: {hardcoded}"


def test_side_and_goal_cards_do_not_shadow_the_translator() -> None:
    """SideCard once defined `const t = (k) => k`, silently disabling i18n."""
    src = _read("components/MessageItem.tsx")
    assert "const t = (k: string)" not in src
    for key in ("side.title", "side.noAnswer", "goal.status.done", "goal.evidence"):
        assert f'"{key}"' in src, f"{key} should come from the dictionary"


def test_document_language_follows_the_ui_language() -> None:
    """A zh-CN document shell with an English UI misleads screen readers."""
    main = _read("main.tsx")
    assert 'setAttribute("lang"' in main
    store = _read("store/uiStore.ts")
    assert 'setAttribute("lang"' in store


def test_mobile_shell_uses_reachable_more_sheet() -> None:
    """Mobile keeps one visible More entry; web/terminal/delivery live in it."""
    src = _read("platform/PlatformShell.tsx")
    assert "MobileToolsSheet" in src
    assert 'aria-label="更多工具"' in src
    assert "<ContextMeter compact />" in src
    assert "<Composer compact />" in src
    assert "<ModelReceiptBar compact />" in src
    for tab in ('"browser"', '"terminal"', '"delivery"'):
        assert tab in src, f"missing mobile workbench tab {tab}"
    assert "全屏打开，可随时返回" in src


def test_composer_mobile_hides_desktop_only_controls() -> None:
    """VIM/effort stay desktop-only on compact composer; mobile placeholder is short."""
    src = _read("components/Composer.tsx")
    assert "{!isMember && !compact && <EffortPicker />}" in src
    assert "{!compact && <button" in src
    assert "composer.mobilePlaceholder" in src
    assert "composer.mobilePlaceholderStreaming" in src


def test_empty_state_has_no_decorative_pill_buttons() -> None:
    """Capability pills looked tappable but were plain spans; keep only real suggestion buttons."""
    src = _read("components/EmptyState.tsx")
    assert "empty.feature" not in src
    assert "features.map" not in src
    # The replacement shortcuts are real buttons wired to real actions.
    for action in ("empty.action.code", "empty.action.memory", "empty.action.sandbox", "empty.action.checkpoints"):
        assert action in src
