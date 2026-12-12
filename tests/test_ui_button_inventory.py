"""Every visible control must be rendered, named, and reachable.

This is an inventory gate, not a claim that every business action has an
end-to-end assertion.  It walks the home shell, all settings tabs and all
workbench tabs in the real browser, then checks that every visible button:

- has a non-empty accessible name (own text/title/aria-label, or a wrapping
  ``<label>`` for switch-style controls);
- has a non-zero hit box;
- did not produce a page/console error while the surface was mounted.

Destructive action *semantics* remain covered by their dedicated tests; this
gate deliberately does not click them.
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
_WORKBENCH_TABS = ("文件", "代码", "变更", "终端", "网页", "运行", "交付", "自动", "团队", "证据")


def _open_settings(page) -> object:
    trigger = page.get_by_role("button", name=re.compile("设置|Settings")).first
    assert trigger.count() == 1
    trigger.click()
    page.wait_for_timeout(350)
    dialog = page.get_by_role("dialog").first
    dialog.wait_for(state="visible")
    return dialog


def _open_workbench(page) -> object:
    menu = page.get_by_title("工具").first
    if menu.count() == 0:
        menu = page.get_by_title("Tools").first
    menu.click()
    page.wait_for_timeout(200)
    page.get_by_role("menuitem").filter(has_text="文件查看器").first.click()
    page.wait_for_timeout(500)
    wb = page.get_by_test_id("workbench")
    wb.wait_for(state="visible")
    return wb


def test_every_visible_button_is_named_and_rendered(tmp_path: Path) -> None:
    errors: list[str] = []
    rows: dict[tuple[str, str, str, str, str], dict[str, object]] = {}

    def collect(scope: str, root) -> None:
        buttons = root.locator("button:visible")
        for index in range(buttons.count()):
            button = buttons.nth(index)
            try:
                info = button.evaluate(
                    """el => {
                      const own = (el.innerText || '').trim();
                      const aria = (el.getAttribute('aria-label') || '').trim();
                      const title = (el.getAttribute('title') || '').trim();
                      const label = (el.closest('label')?.innerText || '').trim();
                      const testid = el.getAttribute('data-testid') || '';
                      const box = el.getBoundingClientRect();
                      return {name: own || aria || title || label, aria, title, testid, html: el.outerHTML.slice(0, 500),
                              width: box.width, height: box.height,
                              disabled: el.disabled === true};
                    }"""
                )
            except Exception:  # noqa: BLE001 - pane may re-render while reading
                continue
            if not info["width"] or not info["height"]:
                errors.append(f"{scope}: zero-size button {info['testid'] or info['name']!r}")
                continue
            key = (scope, str(info["name"]), str(info["title"]), str(info["aria"]), str(info["testid"]))
            rows.setdefault(key, info)
            if not info["name"]:
                errors.append(f"{scope}: unnamed button {info['testid'] or ''!r} {info.get('html', '')}")

    with _live_server(tmp_path) as base, sync_playwright() as playwright:
        browser = launch(playwright)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.set_default_timeout(8000)

        def on_error(exc) -> None:
            errors.append(f"pageerror: {exc}")

        def on_console(msg) -> None:
            if msg.type == "error" and "404 (Not Found)" not in msg.text:
                errors.append(f"console: {msg.text[:200]}")

        page.on("pageerror", on_error)
        page.on("console", on_console)
        page.goto(f"{base}/?onboarding=skip", wait_until="domcontentloaded")
        page.wait_for_timeout(700)

        collect("home", page)

        dialog = _open_settings(page)
        pages = dialog.locator("[data-settings-page]:visible")
        assert pages.count() == _SETTINGS_PAGES
        for page_index in range(_SETTINGS_PAGES):
            pages = dialog.locator("[data-settings-page]:visible")
            pages.nth(page_index).click()
            page.wait_for_timeout(250)
            tabs = dialog.locator("[data-settings-tab]:visible")
            for tab_index in range(tabs.count()):
                tabs = dialog.locator("[data-settings-tab]:visible")
                if tab_index >= tabs.count():
                    break
                tabs.nth(tab_index).click()
                page.wait_for_timeout(250)
                collect(f"settings:{pages.nth(page_index).inner_text().strip()}:{tabs.nth(tab_index).inner_text().strip()}", dialog)
        page.keyboard.press("Escape")
        page.wait_for_timeout(250)

        wb = _open_workbench(page)
        for label in _WORKBENCH_TABS:
            tab = wb.get_by_title(label, exact=True).first
            if tab.count() == 0:
                continue
            tab.click()
            page.wait_for_timeout(300)
            collect(f"workbench:{label}", wb)

        context.close()
        browser.close()

    assert len(rows) >= 100, f"inventory too small: {len(rows)}"
    assert rows, "no visible buttons collected"
    assert errors == [], errors[:20]
    # Keep the count visible in pytest -s runs without making it a brittle assertion.
    print(f"button inventory: {len(rows)} distinct visible controls across home/settings/workbench")
