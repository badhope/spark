"""Top-level surface smoke matrix.

Covers the surfaces that the settings/workbench-only inventory did not:
onboarding, login, profile, help, command palette, every header tools entry,
and the three mobile workbench entries.

Assertions are deliberately about *reachability and control integrity*, not
about pretending that every destructive business action was executed.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from tests._ui_browser import SKIP_REASON, browser_available, launch
from tests.test_ui_browser import _live_server

playwright_api = pytest.importorskip("playwright.sync_api")
sync_playwright = playwright_api.sync_playwright

pytestmark = pytest.mark.skipif(not browser_available(), reason=SKIP_REASON)


def _collect(scope: str, root, rows: set[tuple[str, str, str]], errors: list[str]) -> None:
    buttons = root.locator("button:visible")
    for i in range(buttons.count()):
        try:
            info = buttons.nth(i).evaluate(
                """el => {
                  const name = (el.innerText || el.getAttribute('aria-label') || el.title ||
                                el.closest('label')?.innerText || '').trim();
                  const box = el.getBoundingClientRect();
                  return {name, testid: el.getAttribute('data-testid') || '',
                          w: box.width, h: box.height};
                }"""
            )
        except Exception:  # noqa: BLE001
            continue
        if not info["w"] or not info["h"]:
            errors.append(f"{scope}: zero-size {info['testid'] or info['name']!r}")
            continue
        rows.add((scope, info["name"], info["testid"]))
        if not info["name"]:
            errors.append(f"{scope}: unnamed {info['testid'] or ''!r}")


def test_onboarding_login_profile_help_and_palette(tmp_path: Path) -> None:
    rows: set[tuple[str, str, str]] = set()
    errors: list[str] = []

    with _live_server(tmp_path) as base, sync_playwright() as p:
        browser = launch(p)

        # Onboarding is shown on a fresh storage profile.
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.on("pageerror", lambda exc: errors.append(f"onboarding pageerror: {exc}"))
        page.goto(base, wait_until="domcontentloaded")
        page.wait_for_timeout(500)
        welcome = page.get_by_role("dialog", name="欢迎使用 Spark")
        welcome.wait_for(state="visible")
        _collect("onboarding", welcome, rows, errors)
        welcome.get_by_role("button", name="跳过", exact=True).first.click()
        page.wait_for_timeout(300)
        assert not welcome.is_visible()
        context.close()

        # Login screen: force an unauthenticated probe, then submit invalid creds
        # and verify the form reaches its error state (button is not decorative).
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.on("pageerror", lambda exc: errors.append(f"login pageerror: {exc}"))
        page.route("**/api/auth/me", lambda route: route.fulfill(status=200, content_type="application/json", body='{"authenticated":false}'))
        page.route("**/api/auth/login", lambda route: route.fulfill(status=401, content_type="application/json", body='{"error":"bad credentials"}'))
        page.goto(f"{base}/?login=1", wait_until="domcontentloaded")
        page.wait_for_timeout(400)
        _collect("login", page, rows, errors)
        page.get_by_placeholder("用户名").fill("nobody")
        page.locator('input[type="password"]').fill("wrongpassword")
        login_button = page.get_by_role("button", name="登录", exact=True)
        assert login_button.is_enabled()
        login_button.click()
        page.wait_for_timeout(300)
        assert page.get_by_role("alert").count() == 1
        context.close()

        # Profile page reachable from the desktop sidebar.
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.on("pageerror", lambda exc: errors.append(f"profile pageerror: {exc}"))
        page.goto(f"{base}/?onboarding=skip", wait_until="domcontentloaded")
        page.wait_for_timeout(500)
        page.get_by_role("button", name="我的", exact=True).click()
        page.wait_for_timeout(300)
        _collect("profile", page, rows, errors)
        page.get_by_role("button", name="深色", exact=True).click()
        assert page.evaluate("document.documentElement.getAttribute('data-theme')") == 'dark'
        page.get_by_role("button", name="浅色", exact=True).click()
        page.get_by_role("button", name="English", exact=True).click()
        page.wait_for_timeout(100)
        page.get_by_role("button", name="中文", exact=True).click()
        page.get_by_role("button", name=re.compile("全部设置")).click()
        page.wait_for_timeout(300)
        assert page.get_by_role("dialog").first.is_visible()
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)

        # Return to a clean chat shell; the profile page deliberately has no
        # header help/palette buttons.
        page.goto(f"{base}/?onboarding=skip", wait_until="domcontentloaded")
        page.wait_for_timeout(500)

        # Help and command palette are separate top-level dialogs.
        page.get_by_title(re.compile("快捷键与用法")).first.click()
        page.wait_for_timeout(250)
        help_dialog = page.get_by_role("dialog", name="快捷键与用法")
        help_dialog.wait_for(state="visible")
        _collect("help", help_dialog, rows, errors)
        page.get_by_title("关闭").first.click()
        page.wait_for_timeout(200)

        page.get_by_title(re.compile("命令面板")).first.click()
        page.wait_for_timeout(300)
        palette = page.get_by_role("dialog", name="命令面板")
        palette.wait_for(state="visible")
        _collect("command-palette", palette, rows, errors)
        assert palette.locator("[cmdk-item]").count() >= 10
        palette.get_by_text("打开设置", exact=True).first.click()
        page.wait_for_timeout(600)
        assert page.locator("[data-settings-page]:visible").count() >= 1
        page.keyboard.press("Escape")
        context.close()

        browser.close()

    assert len(rows) >= 20, len(rows)
    for scope in ("onboarding", "login", "profile", "help"):
        assert any(row[0] == scope for row in rows), f"missing scope {scope}"
    assert errors == [], errors[:20]


def test_every_header_tools_entry_opens_or_downloads(tmp_path: Path) -> None:
    workbench_entries = ["文件查看器", "代码", "运行", "自动", "团队", "证据", "网页", "终端"]
    with _live_server(tmp_path) as base, sync_playwright() as p:
        browser = launch(p)
        context = browser.new_context(viewport={"width": 1440, "height": 900}, accept_downloads=True)
        page = context.new_page()
        page.goto(f"{base}/?onboarding=skip", wait_until="domcontentloaded")
        page.wait_for_timeout(600)

        for label in workbench_entries:
            page.get_by_title("工具").first.click()
            page.wait_for_timeout(150)
            assert page.get_by_role("menuitem").count() == 11
            page.get_by_role("menuitem").filter(has_text=label).first.click()
            page.wait_for_timeout(450)
            wb = page.get_by_test_id("workbench")
            wb.wait_for(state="visible")
            wb.get_by_title("收起右侧面板").first.click()
            page.wait_for_timeout(200)

        for label, suffix in [("导出当前会话（Markdown）", ".md"), ("分享会话（单文件 HTML）", ".html")]:
            page.get_by_title("工具").first.click()
            page.wait_for_timeout(150)
            with page.expect_download() as download_info:
                page.get_by_role("menuitem").filter(has_text=label).first.click()
            download = download_info.value
            assert download.suggested_filename.endswith(suffix)
            page.wait_for_timeout(200)

        context.close()
        browser.close()


def test_mobile_tools_sheet_all_three_entries(tmp_path: Path) -> None:
    with _live_server(tmp_path) as base, sync_playwright() as p:
        browser = launch(p)
        context = browser.new_context(viewport={"width": 390, "height": 844})
        page = context.new_page()
        page.goto(f"{base}/?onboarding=skip", wait_until="domcontentloaded")
        page.wait_for_timeout(600)

        for label, close_label in [("网页", "关闭网页"), ("终端", "关闭终端"), ("交付账本", "关闭交付账本")]:
            page.get_by_role("button", name="更多工具").click()
            sheet = page.get_by_role("dialog", name="工作台")
            sheet.wait_for(state="visible")
            assert sheet.get_by_role("button").count() >= 4
            sheet.get_by_role("button", name=re.compile(label)).click()
            page.wait_for_timeout(350)
            page.get_by_role("button", name=close_label).click()
            page.wait_for_timeout(250)

        context.close()
        browser.close()


def test_session_actions_rename_dialog_and_checkpoints(tmp_path: Path) -> None:
    rows: set[tuple[str, str, str]] = set()
    errors: list[str] = []
    with _live_server(tmp_path) as base, sync_playwright() as p:
        browser = launch(p)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.on("pageerror", lambda exc: errors.append(f"session pageerror: {exc}"))
        page.goto(f"{base}/?onboarding=skip", wait_until="domcontentloaded")
        page.wait_for_timeout(600)

        action = page.get_by_role("button", name="会话操作").first
        action.click(force=True)
        page.wait_for_timeout(150)
        for label in ("重命名", "归档", "删除"):
            assert page.get_by_role("button", name=label, exact=True).count() == 1
        page.get_by_role("button", name="重命名", exact=True).click()
        page.wait_for_timeout(250)
        rename = page.get_by_role("dialog", name="重命名会话")
        rename.wait_for(state="visible")
        _collect("session-rename", rename, rows, errors)
        rename.get_by_role("button", name="取消", exact=True).click()
        page.wait_for_timeout(200)
        assert not rename.is_visible()

        page.goto(f"{base}/?onboarding=skip&panel=checkpoints", wait_until="domcontentloaded")
        page.wait_for_timeout(700)
        checkpoint = page.get_by_role("dialog", name="检查点回滚")
        if checkpoint.count():
            checkpoint.first.wait_for(state="visible")
            _collect("checkpoints", checkpoint.first, rows, errors)
            checkpoint.first.get_by_title("关闭").first.click()
        else:
            # Empty-checkpoint deep links may be dismissed by the app; record it
            # rather than pretending the surface rendered.
            errors.append("checkpoints: deep link did not render a dialog")

        context.close()
        browser.close()

    assert errors == [], errors[:20]


def test_deep_links_open_files_settings_and_palette(tmp_path: Path) -> None:
    with _live_server(tmp_path) as base, sync_playwright() as p:
        browser = launch(p)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.goto(f"{base}/?onboarding=skip&panel=files", wait_until="domcontentloaded")
        page.wait_for_timeout(700)
        page.get_by_test_id("workbench").wait_for(state="visible")

        page.goto(f"{base}/?onboarding=skip&panel=settings&tab=appearance", wait_until="domcontentloaded")
        page.locator("[data-settings-page]:visible").first.wait_for(state="visible", timeout=8000)
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)

        page.goto(f"{base}/?onboarding=skip&panel=palette", wait_until="domcontentloaded")
        page.wait_for_timeout(700)
        page.get_by_role("dialog", name="命令面板").wait_for(state="visible")

        context.close()
        browser.close()


def test_workbench_tab_strip_is_readable_and_complete(tmp_path: Path) -> None:
    with _live_server(tmp_path) as base, sync_playwright() as p:
        browser = launch(p)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.goto(f"{base}/?onboarding=skip&panel=files", wait_until="domcontentloaded")
        wb = page.get_by_test_id("workbench")
        wb.wait_for(state="visible")
        tabs = wb.get_by_role("tab")
        assert tabs.count() == 10
        for i in range(tabs.count()):
            box = tabs.nth(i).bounding_box()
            assert box and box["height"] <= 44, f"tab {i} wrapped: {box}"
            assert tabs.nth(i).evaluate("el => getComputedStyle(el).whiteSpace") == "nowrap"
        tabs.nth(1).click()
        page.wait_for_timeout(200)
        assert tabs.nth(1).get_attribute("aria-selected") == "true"
        context.close()
        browser.close()


def test_single_user_profile_hides_account_controls(tmp_path: Path) -> None:
    with _live_server(tmp_path) as base, sync_playwright() as p:
        browser = launch(p)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.goto(f"{base}/?onboarding=skip", wait_until="domcontentloaded")
        page.wait_for_timeout(500)
        page.get_by_role("button", name="我的", exact=True).click()
        page.wait_for_timeout(300)
        assert page.get_by_text("accounts are not enabled").count() == 0
        assert page.get_by_text("单用户模式，当前无需登录").count() == 1
        assert page.get_by_role("button", name="退出登录").count() == 0
        assert page.get_by_text("修改密码").count() == 0
        context.close()
        browser.close()


def test_settings_load_failure_is_visible_and_closable(tmp_path: Path) -> None:
    with _live_server(tmp_path) as base, sync_playwright() as p:
        browser = launch(p)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.route("**/api/config", lambda route: route.fulfill(status=500, content_type="application/json", body='{"error":"boom"}'))
        page.goto(f"{base}/?onboarding=skip&panel=settings", wait_until="domcontentloaded")
        page.get_by_text(re.compile("配置加载失败")).wait_for(state="visible", timeout=8000)
        page.get_by_role("button", name="关闭", exact=True).click()
        page.wait_for_timeout(250)
        assert page.locator("[data-settings-page]:visible").count() == 0
        context.close()
        browser.close()
