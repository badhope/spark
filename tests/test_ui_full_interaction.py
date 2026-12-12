"""Interaction sweep for the current 1.3 Web surface.

The 0.x full-surface suite drove MCP, execution graph and five-tab workbench
surfaces that were intentionally removed from the MVP. This file keeps the
useful part of that sweep — settings, workbench and header entry points — and
tests only surfaces that still exist in 1.3.

Each test starts its own isolated server and browser context.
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

_SETTINGS_PAGES = 3


@pytest.fixture()
def ui(tmp_path: Path):
    with _live_server(tmp_path) as base, sync_playwright() as playwright:
        browser = launch(playwright)
        context = browser.new_context(
            viewport={"width": 1440, "height": 900},
            permissions=["clipboard-read", "clipboard-write"],
            accept_downloads=True,
        )
        page = context.new_page()
        page.set_default_timeout(6000)
        page.goto(f"{base}/?onboarding=skip", wait_until="domcontentloaded")
        page.wait_for_timeout(700)
        try:
            yield page, base
        finally:
            context.close()
            browser.close()


def _watch_errors(page, base: str) -> list[tuple[str, str, str]]:
    errors: list[tuple[str, str, str]] = []
    page.on(
        "console",
        lambda msg: errors.append(("console", msg.type, msg.text[:280]))
        if msg.type == "error" and "404 (Not Found)" not in msg.text
        else None,
    )
    page.on("pageerror", lambda exc: errors.append(("pageerror", "error", str(exc)[:280])))
    page.on(
        "response",
        lambda res: errors.append(("http", str(res.status), res.url))
        if res.status >= 500 and res.url.startswith(base)
        else None,
    )
    return errors


def _settings_content(dialog):
    best = None
    best_len = -1
    for index in range(dialog.locator("div.overflow-y-auto").count()):
        pane = dialog.locator("div.overflow-y-auto").nth(index)
        try:
            length = len(pane.inner_text().strip())
        except Exception:  # noqa: BLE001 - pane can re-render while we read
            continue
        if length > best_len:
            best, best_len = pane, length
    return best


def _open_settings(page):
    trigger = page.get_by_role("button", name=re.compile("设置|Settings")).first
    assert trigger.count() == 1
    trigger.click()
    page.wait_for_timeout(300)
    dialog = page.get_by_role("dialog")
    if dialog.count() == 0:
        dialog.first.wait_for(state="visible", timeout=5000)
    assert dialog.count() >= 1
    return dialog


def _open_tool(page, label: str) -> None:
    menu = page.get_by_title("工具").first
    if menu.count() == 0:
        menu = page.get_by_title("Tools").first
    menu.click()
    page.wait_for_timeout(200)
    page.get_by_role("menuitem").filter(has_text=label).first.click()
    page.wait_for_timeout(500)


def test_settings_groups_and_tabs_render(ui) -> None:
    """The three settings groups and every tab render real content."""
    page, base = ui
    errors = _watch_errors(page, base)
    dialog = _open_settings(page)
    pages = dialog.locator("[data-settings-page]:visible")
    assert pages.count() == _SETTINGS_PAGES, pages.count()
    seen = 0
    for page_index in range(pages.count()):
        pages.nth(page_index).click()
        page.wait_for_timeout(220)
        tabs = dialog.locator("[data-settings-tab]:visible")
        assert tabs.count() >= 2
        for tab_index in range(tabs.count()):
            dialog.locator("[data-settings-tab]:visible").nth(tab_index).click()
            page.wait_for_timeout(240)
            pane = _settings_content(dialog)
            assert pane is not None
            text = pane.inner_text().strip()
            assert len(text) >= 40, (page_index, tab_index)
            assert "加载失败" not in text
            assert "Failed to load" not in text
            seen += 1
    assert seen >= _SETTINGS_PAGES * 2
    page.keyboard.press("Escape")
    assert errors == [], errors


def test_workbench_all_tabs_and_file_actions(ui, tmp_path: Path) -> None:
    """Every workbench tab is reachable; the file tab still previews fixtures."""
    page, base = ui
    errors = _watch_errors(page, base)
    _open_tool(page, "文件查看器")
    wb = page.get_by_test_id("workbench")
    assert wb.is_visible()
    for label in ("文件", "代码", "变更", "终端", "网页", "运行", "交付", "自动", "团队", "证据"):
        button = wb.get_by_title(label, exact=True).first
        assert button.count() == 1, label
        button.click()
        page.wait_for_timeout(400)
        assert wb.is_visible(), label

    # Files: filter and preview the fixture README.
    wb.get_by_title("文件", exact=True).first.click()
    page.wait_for_timeout(300)
    search = wb.locator('input[placeholder*="筛选文件"]')
    search.fill("readme")
    page.wait_for_timeout(250)
    file_button = wb.get_by_role("button").filter(has_text="README.md").first
    assert file_button.count() == 1
    file_button.click()
    page.wait_for_timeout(400)
    assert "file tree fixture" in wb.inner_text()

    # Web: the omnibox exists even before the first live frame arrives.
    wb.get_by_title("网页", exact=True).first.click()
    page.wait_for_timeout(400)
    assert wb.locator('input[placeholder*="输入网址"]').is_visible()
    page.get_by_title("收起右侧面板").click()
    assert errors == [], errors


def test_header_menu_and_mobile_web_entry(ui) -> None:
    """The tools menu and the mobile header both reach the current tabs."""
    page, base = ui
    errors = _watch_errors(page, base)
    trigger = page.get_by_title("工具").first
    trigger.click()
    menu = page.get_by_role("menu")
    menu.wait_for(state="visible")
    assert page.get_by_role("menuitem").filter(has_text="网页").first.count() == 1
    page.keyboard.press("End")
    assert page.get_by_role("menuitem").last.evaluate("el => el === document.activeElement")
    page.keyboard.press("Escape")
    assert page.get_by_role("menu").count() == 0

    _open_tool(page, "网页")
    wb = page.get_by_test_id("workbench")
    assert wb.is_visible()
    assert wb.locator('input[placeholder*="输入网址"]').is_visible()
    page.get_by_title("收起右侧面板").click()

    page.set_viewport_size({"width": 390, "height": 844})
    page.wait_for_timeout(350)
    overflow = page.evaluate(
        "() => document.documentElement.scrollWidth > document.documentElement.clientWidth + 1"
    )
    assert not overflow
    page.get_by_role("button", name="更多工具", exact=True).click()
    sheet = page.get_by_role("dialog", name="工作台")
    sheet.wait_for(state="visible")
    sheet.get_by_role("button").filter(has_text="网页").click()
    page.wait_for_timeout(450)
    assert page.get_by_text("网页", exact=True).first.is_visible()
    assert page.locator('input[placeholder*="输入网址"]').is_visible()
    page.get_by_role("button", name="关闭网页").first.click()
    assert errors == [], errors


def test_workbench_run_panel_shows_inline_shell_output(ui) -> None:
    """A real `!command` result is visible in the Run tab, not only in chat."""
    page, base = ui
    errors = _watch_errors(page, base)
    _open_tool(page, "文件查看器")
    wb = page.get_by_test_id("workbench")
    composer = page.locator("textarea").first
    composer.fill("!echo run-panel-fixture")
    composer.press("Enter")
    page.wait_for_timeout(1200)
    wb.get_by_title("运行", exact=True).first.click()
    page.wait_for_timeout(400)
    run = wb.get_by_test_id("run-panel")
    assert run.is_visible()
    assert "run-panel-fixture" in run.inner_text()
    page.get_by_title("收起右侧面板").click()
    assert errors == [], errors
