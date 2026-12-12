"""UI coverage for the model-settings tab (demo toggle only)."""

from __future__ import annotations

import pytest

from tests._ui_browser import SKIP_REASON, browser_available, launch
from tests.test_ui_model_errors import _get_json, _missing_key_server

playwright_api = pytest.importorskip("playwright.sync_api")
sync_playwright = playwright_api.sync_playwright

pytestmark = pytest.mark.skipif(not browser_available(), reason=SKIP_REASON)


def test_model_profiles_are_collapsible_cards_on_desktop_and_mobile(tmp_path) -> None:
    from spark.config import ModelProfile

    with _missing_key_server(tmp_path) as (base, state):
        state.cfg.model_profiles = [
            ModelProfile(
                id="p1",
                name="公益 V2-Pro",
                provider="openai_compat",
                base_url="https://profile.example/v1",
                model="profile-model",
                api_key="synthetic-key",
            ),
            ModelProfile(
                id="p2",
                name="备用端点",
                provider="openai_compat",
                base_url="https://backup.example/v1",
                model="backup-model",
            ),
        ]
        state.cfg.active_profile_id = "p1"
        with sync_playwright() as playwright:
            browser = launch(playwright)
            for viewport in ({"width": 1280, "height": 900}, {"width": 390, "height": 844}):
                context = browser.new_context(viewport=viewport)
                page = context.new_page()
                page.set_default_timeout(8000)
                page.goto(f"{base}/?onboarding=skip&panel=settings&tab=model", wait_until="domcontentloaded")
                toggle = page.get_by_test_id("model-profiles-toggle")
                toggle.wait_for(state="visible")
                # 档案是切换模型的唯一入口，默认展开；折叠仍可用。
                assert toggle.get_attribute("aria-expanded") == "true"
                card = page.get_by_test_id("model-profile-p1")
                card.wait_for(state="visible")
                toggle.click()
                assert toggle.get_attribute("aria-expanded") == "false"
                toggle.click()
                assert toggle.get_attribute("aria-expanded") == "true"
                card.wait_for(state="visible")
                assert "公益 V2-Pro" in card.inner_text()
                assert "当前" in card.inner_text()
                assert "原生工具" in card.inner_text()
                assert "不启用推理" in card.inner_text()
                assert page.get_by_test_id("model-profile-add").is_visible()
                page.get_by_test_id("model-profile-add").click()
                assert page.get_by_test_id("model-profile-editor").is_visible()
                context.close()
            browser.close()


def test_scanned_models_are_visible_and_selectable_on_mobile(tmp_path) -> None:
    """The scan result must be a real control, not only a datalist hint.

    Mobile browsers do not reliably open ``<datalist>`` suggestions.  A user
    who scans 150 models needs a visible, tappable list that fills the model
    field before saving.
    """
    import json

    with _missing_key_server(tmp_path) as (base, _state):
        with sync_playwright() as playwright:
            browser = launch(playwright)
            context = browser.new_context(viewport={"width": 390, "height": 844})
            page = context.new_page()
            page.set_default_timeout(8000)

            def discover(route):
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({
                        "ok": True,
                        "base_url": "http://127.0.0.1:9/v1",
                        "latency_ms": 12,
                        "models": [
                            {"id": "scan-model-a", "context_length": 32768},
                            {"id": "scan-model-b", "context_length": 131072},
                        ],
                    }),
                )

            def probe(route):
                route.fulfill(
                    status=200,
                    content_type="application/json",
                    body=json.dumps({"ok": False, "error": "fixture probe"}),
                )

            page.route("**/api/models/discover", discover)
            page.route("**/api/test", probe)
            page.goto(f"{base}/?onboarding=skip&panel=settings&tab=model", wait_until="domcontentloaded")
            page.get_by_role("button", name="刷新模型").click()

            select = page.get_by_test_id("model-discovered-select")
            select.wait_for(state="visible")
            assert select.locator("option").count() == 3
            select.select_option("scan-model-b")
            model_input = page.locator('input[list="spark-discovered-models"]')
            assert model_input.input_value() == "scan-model-b"

            context.close()
            browser.close()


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
