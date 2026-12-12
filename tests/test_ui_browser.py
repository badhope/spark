"""End-to-end UI smoke tests driven by a real browser.

These tests start the real FastAPI server (uvicorn in a background thread),
load the built frontend bundle, and click through every reachable surface:
chat, tool calls, approval, file tree, terminal, settings tabs, checkpoints,
replay, command palette, and the office workbench.

The browser is Microsoft Edge via Playwright's ``channel="msedge"`` so no
separate browser download is required.  If Edge is not installed the whole
module skips rather than failing — the same tests run in CI on Ubuntu where
Chromium is installed instead.
"""

from __future__ import annotations

import contextlib
import os
import socket
import threading
import time
from pathlib import Path

import pytest

from tests._ui_browser import SKIP_REASON, browser_available, launch

playwright_api = pytest.importorskip("playwright.sync_api")
sync_playwright = playwright_api.sync_playwright

pytestmark = pytest.mark.skipif(not browser_available(), reason=SKIP_REASON)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@contextlib.contextmanager
def _live_server(tmp_path: Path, store=None):
    if os.environ.get("SPARK_UI_BASE"):
        yield os.environ["SPARK_UI_BASE"]
        return
    (tmp_path / "README.md").write_text("# Demo workspace\n\nfile tree fixture\n", encoding="utf-8")
    from spark.config import SparkConfig
    from spark.store import SessionStore
    from spark.web.server import build_web_server

    cfg = SparkConfig()
    cfg.provider.name = "mock"
    cfg.provider.base_url = "http://localhost:9999/v1"
    cfg.provider.model = "mock-model"
    cfg.agent.approval = "full-auto"
    cfg.agent.sandbox_mode = "workspace"
    if store is None:
        store = SessionStore(tmp_path / "spark.db")
    port = _free_port()
    server, state = build_web_server(
        workdir=tmp_path, cfg=cfg, store=store, host="127.0.0.1", port=port
    )
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    for _ in range(300):
        with contextlib.suppress(OSError):
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                break
        time.sleep(0.1)
    try:
        yield base
    finally:
        server.shutdown()
        server.server_close()
        state.close()
        store.close()




@pytest.fixture()
def page(tmp_path: Path):
    with _live_server(tmp_path) as base, sync_playwright() as playwright:
        browser = launch(playwright)
        context = browser.new_context(viewport={"width": 1440, "height": 900})
        page = context.new_page()
        page.set_default_timeout(4000)
        page.goto(f"{base}/?onboarding=skip", wait_until="domcontentloaded")
        page.wait_for_timeout(600)
        try:
            yield page, base
        finally:
            context.close()
            browser.close()


def _open_tool(page, label: str) -> None:
    """Secondary tools live behind the header '工具' menu now."""
    menu = page.get_by_title("工具").first
    if menu.count() == 0:
        menu = page.get_by_title("Tools").first
    menu.click()
    page.wait_for_timeout(200)
    page.get_by_role("menuitem").filter(has_text=label).first.click()
    page.wait_for_timeout(500)


def test_shell_renders_core_surfaces(page) -> None:
    page, _base = page
    assert page.title()
    for title in ("命令面板", "工作台", "工具"):
        assert page.get_by_title(title).count() >= 1, title
    _open_tool(page, "文件查看器")
    # Files now lives inside the single Workbench surface, not a separate dialog.
    assert page.get_by_test_id("workbench").count() == 1
    assert page.get_by_title("文件").count() >= 1


def _settings_content(dialog):
    """The content pane is the scroll container with the most rendered text.

    ``overflow-y-auto`` also matches the nav list and inner lists, so picking
    the first/last one silently tests the wrong pane (memory tab looked empty).
    """
    best = None
    best_len = -1
    panes = dialog.locator("div.overflow-y-auto")
    for index in range(panes.count()):
        pane = panes.nth(index)
        length = len(pane.inner_text().strip())
        if length > best_len:
            best, best_len = pane, length
    return best


def test_settings_all_tabs_render_without_errors(page) -> None:
    """Every settings tab must render real content, not a blank pane."""
    page, _base = page
    page.get_by_role("button", name="设置").first.click()
    dialog = page.get_by_role("dialog")
    dialog.wait_for(state="visible")
    pages = dialog.locator("[data-settings-page]:visible")
    assert pages.count() == 3, pages.count()
    problems: list[str] = []
    for pi in range(pages.count()):
        pages.nth(pi).click()
        page.wait_for_timeout(220)
        tabs = dialog.locator("[data-settings-tab]:visible")
        for ti in range(tabs.count()):
            tab = tabs.nth(ti)
            label = tab.inner_text().strip()
            tab.click()
            page.wait_for_timeout(220)
            text = _settings_content(dialog).inner_text()
            if len(text.strip()) < 40:
                problems.append(f"{label}: blank")
            if "加载失败" in text or "Failed to load" in text:
                problems.append(f"{label}: load failure")
    page.get_by_title("关闭").first.click()
    assert not problems, problems


def test_mcp_settings_adds_row_and_opens_registry(page) -> None:
    """1.4 MCP page: empty state, add-server form and Registry entry work."""
    page, base = page
    page.goto(f"{base}/?onboarding=skip&panel=settings&tab=mcp", wait_until="domcontentloaded")
    dialog = page.get_by_role("dialog")
    dialog.wait_for(state="visible")
    # Config can take longer than the 700ms paint budget under a loaded
    # browser shard.  Wait for the real pane instead of asserting the
    # transient loading state; a genuinely stuck fetch still fails at 5s.
    dialog.get_by_text("MCP 服务器", exact=False).first.wait_for(state="visible", timeout=5000)
    text = dialog.inner_text()
    assert "MCP 服务器" in text
    assert "还没有 MCP server" in text

    dialog.get_by_role("button", name="添加服务器").click()
    page.wait_for_timeout(250)
    assert dialog.locator('input[aria-label="名称"]').count() == 1
    assert "传输方式" in dialog.inner_text()
    assert dialog.locator('input[placeholder="read_* write_file"]').count() == 1

    dialog.get_by_role("button", name="从 Registry 浏览").click()
    page.wait_for_timeout(500)
    dialogs = page.get_by_role("dialog")
    assert dialogs.count() == 2
    assert "浏览 MCP Registry" in dialogs.last.inner_text()
    page.keyboard.press("Escape")
    page.wait_for_timeout(200)
    assert page.get_by_role("dialog").count() == 1


def test_settings_controls_are_clickable(page) -> None:
    """Click the controls on every settings tab and keep going through re-renders.

    Clicking a control can replace the pane content, so the button list is
    re-read after every click instead of holding stale locators.
    """
    page, _base = page
    page.get_by_role("button", name="设置").first.click()
    dialog = page.get_by_role("dialog")
    dialog.wait_for(state="visible")
    pages = dialog.locator("[data-settings-page]:visible")
    assert pages.count() == 3, pages.count()
    clicked = 0
    skipped: list[str] = []
    for pi in range(pages.count()):
        if dialog.count() == 0 or not dialog.first.is_visible():
            break
        pages.nth(pi).click()
        page.wait_for_timeout(200)
        tabs = dialog.locator("[data-settings-tab]:visible")
        for ti in range(tabs.count()):
            if dialog.count() == 0 or not dialog.first.is_visible():
                break
            dialog.locator("[data-settings-tab]:visible").nth(ti).click()
            page.wait_for_timeout(200)
            seen = 0
            # All non-destructive controls, not an arbitrary first-10 sample.
            # The old cap meant deeper controls in a long tab were never
            # exercised; 200 is only a runaway guard.
            while seen < 200:
                content = _settings_content(dialog)
                if content is None:
                    break
                buttons = content.locator("button:visible")
                total = buttons.count()
                if seen >= total:
                    break
                btn = buttons.nth(seen)
                seen += 1
                try:
                    title = (btn.get_attribute("title") or "") + " " + btn.inner_text()
                except Exception:  # noqa: BLE001 - pane re-rendered under us
                    continue
                if any(
                    k in title
                    for k in (
                        "删除", "卸载", "重置", "清空", "关闭", "取消", "停止",
                        "Delete", "Remove", "Reset", "Clear", "Close", "Cancel", "Stop",
                    )
                ):
                    skipped.append(title.strip()[:40])
                    continue
                try:
                    btn.click(timeout=2000)
                    clicked += 1
                    page.wait_for_timeout(80)
                    # Some controls open a nested confirmation; dismiss it so the
                    # next tab is not blocked by an invisible overlay.
                    if page.get_by_role("dialog").count() > 1:
                        page.keyboard.press("Escape")
                        page.wait_for_timeout(150)
                except Exception:  # noqa: BLE001 - disabled or overlay is fine
                    continue
    # A click may leave a nested dialog/pane open; Escape first, then the X.
    for _ in range(3):
        if page.get_by_role("dialog").count() == 0:
            break
        page.keyboard.press("Escape")
        page.wait_for_timeout(200)
    assert clicked > 25, (clicked, skipped)


def test_remote_pairing_hash_renders_unlock_surface(page) -> None:
    page, base = page
    page.goto(f"{base}/#pair=000000", wait_until="domcontentloaded")
    page.wait_for_timeout(500)
    assert "连接到工作区" in page.inner_text("body")


def test_send_message_and_tool_call(page) -> None:
    page, _base = page
    composer = page.get_by_placeholder("给 Spark 发送任务，Enter 发送 / Shift+Enter 换行（/test 跑测试）")
    composer.fill("请 list 当前工作区文件")
    page.get_by_title("发送").click()
    page.wait_for_function(
        "() => document.body.innerText.includes('list_dir') && document.body.innerText.includes('完成')",
        timeout=30000,
    )
    body = page.inner_text("body")
    assert "list_dir" in body
    assert "完成" in body


def test_file_tree_and_preview(page) -> None:
    page, _base = page
    page.get_by_title("工作台（文件 / 代码 / 变更 / 终端 / 网页 / 运行 / 交付）").click()
    page.wait_for_timeout(500)
    workbench = page.get_by_test_id("workbench")
    readme = workbench.get_by_role("button").filter(has_text="README.md").first
    readme.click()
    page.wait_for_timeout(800)
    assert "Spark" in page.inner_text("body")


def test_terminal_executes_command(page) -> None:
    from spark.platform_compat import pty_supported

    page, _base = page
    _open_tool(page, "终端")
    page.wait_for_timeout(800)
    if not pty_supported():
        # The UI is right to report the missing backend; asserting a command ran
        # would demand a capability this machine does not have. Skip, so the
        # result never reads as "the terminal works" when it was not exercised.
        assert "不支持伪终端" in page.get_by_test_id("workbench").inner_text()
        page.get_by_title("收起右侧面板").click()
        pytest.skip("no PTY backend here (install the `pty` extra)")
    page.get_by_test_id("workbench").locator('textarea[aria-label="Terminal input"]').focus()
    page.keyboard.type("echo spark-ui-ok", delay=60)
    page.keyboard.press("Enter")
    # PTY output arrives asynchronously and can lag when the whole browser
    # suite runs in parallel with other servers; poll instead of a fixed sleep.
    deadline = time.monotonic() + 8
    text = ""
    while time.monotonic() < deadline:
        text = page.get_by_test_id("workbench").inner_text()
        if "spark-ui-ok" in text:
            break
        page.wait_for_timeout(250)
    assert "spark-ui-ok" in text, text[-600:]
    page.get_by_title("收起右侧面板").click()


def test_command_palette_opens(page) -> None:
    page, _base = page
    page.get_by_title("命令面板 (Ctrl+K)").click()
    page.wait_for_timeout(400)
    assert page.get_by_role("dialog").count() >= 1
    page.keyboard.press("Escape")


def test_office_workbench_renders(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from spark.config import SparkConfig
    from spark.control.app import create_app
    from spark.control.settings import ControlSettings

    settings = ControlSettings(
        database_url=f"sqlite:///{(tmp_path / 'control.db').as_posix()}",
        artifact_root=str(tmp_path / "artifacts"),
        auth_mode="dev",
        allow_dev_auth=True,
    )
    app = create_app(settings, cfg=SparkConfig())
    with TestClient(app) as client:
        html = client.get("/office")
        assert html.status_code == 200
        body = html.text
        for anchor in ("generate", "report-generate", "document-file", "imap-fetch"):
            assert anchor in body, anchor
        meeting = client.post(
            "/api/v1/office/meetings",
            json={"title": "UI 会议", "transcript": "参会：甲\n决定：通过\n行动项：补测试，负责人：甲，截止：2026-12-01"},
        )
        assert meeting.status_code == 201


def test_workbench_all_tabs_render(page) -> None:
    """Workbench tabs must all be reachable; none may be blank or dead."""
    page, _base = page
    _open_tool(page, "文件查看器")
    workbench = page.get_by_test_id("workbench")
    assert workbench.count() == 1
    for label in ("文件", "代码", "变更", "终端", "网页", "运行", "交付", "自动", "团队", "证据"):
        button = workbench.get_by_title(label, exact=True).first
        assert button.count() >= 1, label
        button.click()
        page.wait_for_timeout(400)
        # The panel body must still be present after the lazy tab loads.
        assert workbench.is_visible(), label
        assert workbench.inner_text().strip(), label
        if label == "交付":
            assert workbench.get_by_test_id("delivery-panel").is_visible()


def test_delivery_panel_shows_queue_tasks(page) -> None:
    """Delivery panel is also the visible top of the task queue, not a dead ledger."""
    page, base = page
    paused = page.request.post(f"{base}/api/queue", data={"action": "pause"})
    assert paused.ok, paused.text()
    created = page.request.post(
        f"{base}/api/queue",
        data={"action": "create", "title": "UI 队列任务", "prompt": "只排队，不执行"},
    )
    assert created.ok, created.text()

    _open_tool(page, "文件查看器")
    workbench = page.get_by_test_id("workbench")
    workbench.get_by_title("交付", exact=True).first.click()
    panel = workbench.get_by_test_id("delivery-panel")
    page.wait_for_function(
        "() => document.querySelector('[data-testid=\"delivery-panel\"]')?.innerText.includes('UI 队列任务')",
        timeout=8000,
    )
    queue = panel.get_by_test_id("delivery-task-queue")
    assert queue.is_visible()
    assert "任务队列" in queue.inner_text()
    assert "排队" in queue.inner_text()
    assert "已暂停" in queue.inner_text()


def test_queued_task_creates_delivery_and_accepts(page) -> None:
    """A real queue task must reach the ledger and survive numeric checkpoints."""
    page, base = page
    created = page.request.post(
        f"{base}/api/queue",
        data={"action": "create", "title": "队列 UI 验收", "prompt": "请 write 队列验收文件"},
    )
    assert created.ok, created.text()
    task_id = created.json()["task"]["id"]

    deadline = time.monotonic() + 30
    status = ""
    while time.monotonic() < deadline:
        tasks = page.request.get(f"{base}/api/queue").json()["tasks"]
        task = next((item for item in tasks if item.get("id") == task_id), None)
        status = (task or {}).get("status", "")
        if status in {"ok", "failed", "cancelled"}:
            break
        page.wait_for_timeout(500)
    assert status == "ok", status

    _open_tool(page, "文件查看器")
    workbench = page.get_by_test_id("workbench")
    workbench.get_by_title("交付", exact=True).first.click()
    panel = workbench.get_by_test_id("delivery-panel")
    task_row = panel.get_by_test_id("delivery-task-row").filter(has_text="队列 UI 验收").first
    task_row.wait_for()
    task_row.get_by_test_id("delivery-task-summary").click()
    detail = panel.get_by_test_id("delivery-task-detail")
    detail.wait_for()
    detail_text = detail.inner_text()
    assert "请 write 队列验收文件" in detail_text
    assert "工作目录" in detail_text
    assert "会话" in detail_text

    detail.get_by_role("button", name="查看交付", exact=True).click()
    row = panel.get_by_test_id("delivery-row").filter(has_text="队列 UI 验收").first
    row.wait_for()
    page.wait_for_timeout(300)
    assert "界面渲染出错" not in page.inner_text("body")
    assert "#" in row.inner_text()  # numeric checkpoint must render, not throw

    row.get_by_role("button", name="接受", exact=True).click()
    dialog = page.get_by_role("dialog")
    assert dialog.count() == 1
    dialog.get_by_role("button", name="接受", exact=True).click()
    page.wait_for_function(
        "() => document.querySelector('[data-testid=\"delivery-panel\"]')?.innerText.includes('已接受')",
        timeout=8000,
    )


def test_mobile_delivery_ledger_opens(page) -> None:
    """Phone shell exposes the delivery ledger as a full-screen surface."""
    page, _base = page
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(700)
    page.get_by_role("button", name="更多工具", exact=True).click()
    sheet = page.get_by_role("dialog", name="工作台")
    sheet.wait_for(state="visible")
    sheet.get_by_role("button").filter(has_text="交付账本").click()
    page.wait_for_timeout(500)
    panel = page.get_by_test_id("delivery-panel")
    assert panel.is_visible()
    assert "没有交付记录" in panel.inner_text() or "还没有交付记录" in panel.inner_text()
    assert page.evaluate(
        "() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"
    )
    page.get_by_role("button", name="关闭交付账本").click()
    page.wait_for_timeout(250)
    assert panel.count() == 0


def test_mobile_task_detail_keeps_layout(page) -> None:
    """Phone ledger must expose queue details without horizontal spill."""
    page, base = page
    page.set_viewport_size({"width": 390, "height": 844})
    long_title = "移动端任务详情 " + "超长标题" * 5
    long_prompt = "请 write 移动端验收文件；这是一段用于检查手机换行和横向溢出的长指令：" + "检查布局边界。" * 8
    created = page.request.post(
        f"{base}/api/queue",
        data={"action": "create", "title": long_title, "prompt": long_prompt},
    )
    assert created.ok, created.text()
    task_id = created.json()["task"]["id"]
    deadline = time.monotonic() + 30
    status = ""
    while time.monotonic() < deadline:
        tasks = page.request.get(f"{base}/api/queue").json()["tasks"]
        task = next((item for item in tasks if item.get("id") == task_id), None)
        status = (task or {}).get("status", "")
        if status in {"ok", "failed", "cancelled"}:
            break
        page.wait_for_timeout(500)
    assert status == "ok", status

    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(700)
    page.get_by_role("button", name="更多工具", exact=True).click()
    page.get_by_role("dialog", name="工作台").get_by_role("button").filter(has_text="交付账本").click()
    page.wait_for_timeout(400)
    panel = page.get_by_test_id("delivery-panel")
    task_row = panel.get_by_test_id("delivery-task-row").filter(has_text=long_title).first
    task_row.wait_for()
    task_row.get_by_test_id("delivery-task-summary").click()
    detail = panel.get_by_test_id("delivery-task-detail")
    detail.wait_for()
    assert long_prompt in detail.inner_text()
    queue = panel.get_by_test_id("delivery-task-queue")
    assert "排队 0" in queue.inner_text()
    assert "失败 0" in queue.inner_text()
    assert page.evaluate(
        "() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"
    )

    # 交付卡操作栏在手机上必须把接受/拒绝放在同一行，不能把拒绝挤到第二行。
    delivery = panel.get_by_test_id("delivery-row").first
    delivery.click()
    page.wait_for_timeout(250)
    accept = delivery.get_by_role("button", name="接受", exact=True)
    reject = delivery.get_by_role("button", name="拒绝", exact=True)
    accept.wait_for()
    reject.wait_for()
    accept_box = accept.bounding_box()
    reject_box = reject.bounding_box()
    assert accept_box and reject_box
    assert abs(accept_box["y"] - reject_box["y"]) <= 4
    assert page.evaluate(
        "() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"
    )
    page.get_by_role("button", name="关闭交付账本").click()


def test_mobile_settings_uses_full_viewport(page) -> None:
    """Phone settings must not leave a desktop-style blurred gutter."""
    page, base = page
    page.set_viewport_size({"width": 390, "height": 844})
    page.goto(f"{base}/?onboarding=skip&panel=settings&tab=model", wait_until="domcontentloaded")
    dialog = page.get_by_role("dialog")
    dialog.wait_for(state="visible")
    box = dialog.bounding_box()
    assert box and box["x"] == 0 and box["width"] == 390
    # The viewport assertion above is geometry; wait for fetched config before
    # asserting model text so a slow config round-trip does not look like a
    # broken settings view.
    dialog.get_by_text("当前：Mock 展示模式", exact=False).first.wait_for(state="visible", timeout=5000)
    text = dialog.inner_text()
    assert "当前：Mock 展示模式" in text
    assert "退出演示，恢复真实模型" in text
    assert page.evaluate(
        "() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"
    )
    content = _settings_content(dialog)
    content.evaluate("e => { e.scrollTop = e.scrollHeight - e.clientHeight }")
    page.wait_for_timeout(200)
    assert page.evaluate(
        "() => document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"
    )
    page.get_by_title("关闭").first.click()


def test_composer_vim_keys_are_real(page) -> None:
    """Vim 开关必须真正接管 textarea 键位，而不是只改一个角标。"""
    page, _base = page
    button = page.locator("button", has_text="VIM").first
    assert button.count() == 1
    button.click()
    ta = page.locator("textarea").first
    ta.click()
    ta.press("Escape")
    assert "VIM N" in button.inner_text().replace("\n", " ")
    ta.press("i")
    page.wait_for_timeout(150)
    assert "VIM I" in button.inner_text().replace("\n", " ")
    ta.type("abc")
    assert ta.input_value() == "abc"
    ta.press("Escape")
    page.wait_for_timeout(100)
    ta.press("0")
    ta.press("x")
    assert ta.input_value() == "bc"
    ta.press("i")
    page.wait_for_timeout(150)
    assert "VIM I" in button.inner_text().replace("\n", " ")
    ta.type("d")
    assert ta.input_value() == "dbc"


def test_active_goal_survives_reload_and_offers_resume(page) -> None:
    """刷新后活跃目标仍可见；这是跨重启续跑的入口，不靠内存事件。"""
    page, base = page
    import json
    import urllib.request

    data = json.dumps({"prompt": "/goal 刷新后继续这个目标"}).encode("utf-8")
    req = urllib.request.Request(
        f"{base}/api/chat",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        assert resp.status == 200
    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(600)
    banner = page.get_by_text("目标仍在进行：刷新后继续这个目标")
    assert banner.count() == 1
    assert page.get_by_role("button", name="继续推进").count() == 1

def test_mobile_browser_auto_uses_mobile_viewport(tmp_path: Path) -> None:
    """Opening the web tab on a 390px screen must reflow the shared Playwright
    page to a phone viewport, and the toggle must restore the desktop size."""
    import json
    import urllib.request

    html = tmp_path / "probe.html"
    html.write_text(
        "<html><body><h1>Browser viewport probe</h1><p>readable text</p></body></html>",
        encoding="utf-8",
    )
    with _live_server(tmp_path) as base:
        req = urllib.request.Request(
            f"{base}/api/browser/navigate",
            data=json.dumps({"url": html.as_uri()}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10) as response:
            assert response.status == 200
        with sync_playwright() as playwright:
            browser = launch(playwright)
            context = browser.new_context(viewport={"width": 390, "height": 844})
            page = context.new_page()
            page.set_default_timeout(8000)
            try:
                page.goto(f"{base}/?onboarding=skip", wait_until="domcontentloaded")
                page.wait_for_timeout(500)
                page.get_by_role("button", name="更多工具", exact=True).click()
                page.get_by_role("dialog", name="工作台").get_by_role("button").filter(has_text="网页").click()
                page.wait_for_timeout(1600)
                toggle = page.get_by_test_id("browser-viewport-toggle")
                assert toggle.inner_text() == "桌面视图"
                state = json.loads(
                    urllib.request.urlopen(f"{base}/api/browser/state", timeout=5).read()
                )
                assert state["viewport"]["width"] == 390
                toggle.click()
                page.wait_for_timeout(900)
                state = json.loads(
                    urllib.request.urlopen(f"{base}/api/browser/state", timeout=5).read()
                )
                assert state["viewport"]["width"] == 1280
            finally:
                context.close()
                browser.close()


def test_mobile_image_tool_card_keeps_preview_after_history_reload(tmp_path: Path) -> None:
    """A persisted image tool result is JSON text; the reloaded card must still
    resolve ``images[].url`` and render the generated file, not raw JSON."""
    import base64
    import json

    from spark.models import ChatMessage, ToolCall
    from spark.store import SessionStore

    workdir = tmp_path
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg=="
    )
    image_dir = workdir / ".spark" / "images"
    image_dir.mkdir(parents=True)
    (image_dir / "probe.png").write_bytes(png)
    rel = ".spark/images/probe.png"
    store = SessionStore(workdir / "spark.db")
    sid = store.create_session(workdir, "mock-model", title="图片卡回归")
    store.append_message(sid, ChatMessage(role="user", content="生成一张验收图"))
    store.append_message(
        sid,
        ChatMessage(
            role="assistant",
            content="",
            tool_calls=[
                ToolCall(
                    id="img-history",
                    name="generate_image",
                    arguments={"prompt": "验收图", "size": "512x512"},
                )
            ],
        ),
    )
    store.append_message(
        sid,
        ChatMessage(
            role="tool",
            content=json.dumps(
                {
                    "prompt": "验收图",
                    "images": [{"path": rel, "url": f"/api/files?path={rel}"}],
                }
            ),
            tool_call_id="img-history",
            name="generate_image",
            tool_ok=True,
        ),
    )
    store.append_message(sid, ChatMessage(role="assistant", content="图片已生成。"))
    with _live_server(tmp_path, store=store) as base:
        import urllib.request
        req = urllib.request.Request(
            f"{base}/api/sessions/switch",
            data=json.dumps({"session_id": sid}).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as response:
            assert response.status == 200
        with sync_playwright() as playwright:
            browser = launch(playwright)
            context = browser.new_context(viewport={"width": 390, "height": 844})
            page = context.new_page()
            page.set_default_timeout(7000)
            try:
                page.goto(f"{base}/?onboarding=skip", wait_until="domcontentloaded")
                page.wait_for_timeout(700)
                page.get_by_text("generate_image", exact=True).first.click()
                page.wait_for_timeout(300)
                images = page.locator("img")
                assert images.count() == 1
                assert images.first.evaluate("(node) => node.naturalWidth") > 0
            finally:
                context.close()
                browser.close()



def test_refresh_returns_to_chat_not_stale_profile(page) -> None:
    """A stale `spark-page=profile` must not make settings the app home."""
    page, _base = page
    page.evaluate("localStorage.setItem('spark-page', 'profile')")
    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(700)
    assert page.locator("textarea").first.is_visible()
    assert page.get_by_text("管理员 · 完整工作台").count() == 0


def test_mobile_settings_tabs_and_theme_are_interactive(page) -> None:
    """Settings must respond on a phone: switch tab and apply a theme."""
    page, _base = page
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(700)
    page.get_by_role("button", name="切换模型", exact=True).click()
    dialog = page.get_by_role("dialog", name="设置")
    dialog.wait_for(state="visible")
    dialog.get_by_role("button", name="外观", exact=True).first.click()
    page.wait_for_timeout(250)
    dialog.get_by_role("button", name="深色", exact=True).first.click()
    page.wait_for_timeout(350)
    assert page.locator("html").get_attribute("data-theme") == "dark"
    dialog.get_by_role("button", name="浅色", exact=True).first.click()
    page.wait_for_timeout(350)
    assert page.locator("html").get_attribute("data-theme") == "light"
    page.get_by_role("dialog", name="设置").get_by_role("button", name="关闭", exact=True).first.click()
    page.wait_for_timeout(250)
    assert page.get_by_role("dialog", name="设置").count() == 0



def test_empty_state_shortcuts_are_real_actions(page) -> None:
    """Quick capability chips must open real surfaces, not look pretty and do nothing."""
    page, _base = page
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(700)
    page.get_by_role("button", name="新建会话", exact=True).click()
    page.wait_for_timeout(400)

    page.get_by_role("button", name="长程记忆", exact=True).click()
    memory = page.get_by_role("dialog", name="设置")
    memory.wait_for(state="visible")
    assert "记忆" in memory.inner_text()
    page.keyboard.press("Escape")
    page.wait_for_timeout(250)

    page.get_by_role("button", name="沙箱安全执行", exact=True).click()
    security = page.get_by_role("dialog", name="设置")
    security.wait_for(state="visible")
    assert "沙箱" in security.inner_text()
    page.keyboard.press("Escape")
    page.wait_for_timeout(250)

    page.get_by_role("button", name="检查点回滚", exact=True).click()
    checkpoints = page.get_by_role("dialog", name="检查点")
    checkpoints.wait_for(state="visible")
    page.keyboard.press("Escape")
    page.wait_for_timeout(250)

    page.get_by_role("button", name="代码生成与重构", exact=True).click()
    page.wait_for_timeout(250)
    assert page.locator("textarea").first.input_value().strip()


def test_memory_archive_and_restore_round_trip(page) -> None:
    """Soft delete must be reversible from the same memory shelf."""
    page, _base = page
    page.set_viewport_size({"width": 390, "height": 844})
    page.reload(wait_until="domcontentloaded")
    page.wait_for_timeout(700)
    page.get_by_role("button", name="新建会话", exact=True).click()
    page.wait_for_timeout(300)
    page.get_by_role("button", name="长程记忆", exact=True).click()
    dialog = page.get_by_role("dialog", name="设置")
    dialog.wait_for(state="visible")
    box = dialog.get_by_placeholder("写一条值得长期保留的偏好、项目事实或经验…")
    box.fill("浏览器回归：可归档也可恢复的记忆")
    dialog.get_by_role("button", name="添加记忆", exact=True).click()
    dialog.get_by_text("浏览器回归：可归档也可恢复的记忆", exact=True).wait_for(state="visible")

    dialog.get_by_title("归档").first.click()
    dialog.get_by_text("已归档", exact=True).first.wait_for(state="visible")
    dialog.get_by_title("恢复").first.click()
    dialog.get_by_text("已归档", exact=True).first.wait_for(state="detached")
    assert dialog.get_by_text("浏览器回归：可归档也可恢复的记忆", exact=True).count() == 1
