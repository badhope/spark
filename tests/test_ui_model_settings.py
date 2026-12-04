"""UI coverage for the model-settings tab (demo toggle only)."""

from __future__ import annotations

import pytest

from tests._ui_browser import SKIP_REASON, browser_available, launch
from tests.test_ui_model_errors import _get_json, _missing_key_server

playwright_api = pytest.importorskip("playwright.sync_api")
sync_playwright = playwright_api.sync_playwright

pytestmark = pytest.mark.skipif(not browser_available(), reason=SKIP_REASON)


def test_demo_toggle_one_click_and_restores_real_error(tmp_path, monkeypatch) -> None:
    with _missing_key_server(tmp_path) as (base, _state):
        with sync_playwright() as playwright:
            browser = launch(playwright)
            context = browser.new_context(viewport={"width": 1280, "height": 900})
            page = context.new_page()
            page.set_default_timeout(8000)
            page.goto(f"{base}/?onboarding=skip&panel=settings&tab=model", wait_until="domcontentloaded")
            toggle = page.get_by_test_id("demo-mode-toggle")
            toggle.wait_for(state="visible")
            assert "进入 Mock 展示模式" in toggle.inner_text()
            toggle.click()
            page.wait_for_timeout(1200)
            status = _get_json(f"{base}/api/status")
            assert status["provider"] == "mock"
            assert status["demo_mode"] is True
            assert "退出演示" in toggle.inner_text()

            toggle.click()
            page.wait_for_timeout(1200)
            status = _get_json(f"{base}/api/status")
            assert status["provider"] == "openai_compat"
            assert status["demo_mode"] is False
            assert status["model_status"]["ready"] is False
            assert status["model_status"]["issue"]["code"] == "missing_api_key"
            context.close()
            browser.close()
