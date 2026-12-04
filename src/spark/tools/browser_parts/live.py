"""Browser live state helpers."""

from __future__ import annotations

import os
import threading
from pathlib import Path
from typing import Any

from spark.browser_policy import DEFAULT_SENSITIVE_RULES, host_of_url
from spark.browser_policy import guard as site_guard
from spark.tools.browser_parts.base import (
    DEFAULT_BROWSER_HOME,
    DEFAULT_BROWSER_SEARCH,
    BrowserError,
    _engine_channel,
    _engine_family,
    browser_options,
    normalize_navigation_target,
)
from spark.tools.browser_parts.inspect import _page_title, _snapshot
from spark.tools.browser_parts.worker import _Worker

_workers: dict[str, _Worker] = {}
_lock = threading.Lock()
_revision = 0


def _touch() -> int:
    """Mark the live viewport dirty after any page-changing action."""
    global _revision
    with _lock:
        _revision += 1
        return _revision


def live_revision() -> int:
    with _lock:
        return _revision


def has_worker(workdir: Path) -> bool:
    key = str(workdir.resolve())
    with _lock:
        return key in _workers


def tab_host(workdir: Path, index: int) -> str:
    """Return the host of a specific tab without starting an idle browser."""
    key = str(workdir.resolve())
    with _lock:
        worker = _workers.get(key)
    if worker is None or worker._startup_error is not None:
        return ""
    try:
        return str(
            worker.call(
                lambda _page: host_of_url(worker._pages[index].url)
                if 0 <= index < len(worker._pages)
                else ""
            )
        )
    except Exception:
        return ""


def current_host(workdir: Path) -> str:
    """Return the active page host without starting an idle browser."""
    key = str(workdir.resolve())
    with _lock:
        worker = _workers.get(key)
    if worker is None or worker._startup_error is not None:
        return ""
    try:
        return host_of_url(str(worker.call(lambda page: page.url)))
    except Exception:
        return ""


def evaluate_call_guard(
    cfg: Any,
    tool_name: str,
    args: dict[str, Any],
    workdir: Path,
    *,
    host: str | None = None,
) -> tuple[str, str]:
    """Compute the per-domain guard for one browser call.

    Called by the approval layer before execution. Navigation tools use their
    target URL; page actions use the current tab's host. When there is no host
    (file:// or no worker), rules do not apply.
    """
    options = browser_options(cfg)
    host = host or ""
    if tool_name == "browser_open":
        target = normalize_navigation_target(str(args.get("url") or ""))
        host = host_of_url(target)
    elif tool_name == "browser_search":
        host = host_of_url(DEFAULT_BROWSER_SEARCH)
    elif tool_name == "browser_tabs":
        action = str(args.get("action") or "list")
        if action == "select":
            raw_index = args.get("index", -1)
            index = int(raw_index) if raw_index is not None else -1
            host = tab_host(workdir, index)
        elif action == "new":
            target = normalize_navigation_target(str(args.get("url") or ""))
            host = host_of_url(target)
        elif not host:
            host = current_host(workdir)
    elif not host:
        host = current_host(workdir)
    return site_guard(
        list(options.site_rules),
        tool_name,
        host,
        args,
        fallback_rules=DEFAULT_SENSITIVE_RULES,
    )


def browser_install_hint(engine: str, error: str) -> str:
    """Turn a Playwright launch error into the shortest actionable fix."""
    family = _engine_family(engine)
    lowered = error.lower()
    if any(
        token in lowered
        for token in (
            "missing dependencies",
            "host system is missing",
            "libnss",
            "libgbm",
            "libwoff",
            "libharfbuzz",
            "libvpx",
            "error while loading shared libraries",
            "shared libraries",
        )
    ):
        return (
            'sudo -n env PATH="$PATH" "$(which python)" -m playwright install-deps '
            + family
        )
    if any(
        token in lowered
        for token in ("executable doesn't exist", "executable not found", "no such file")
    ):
        return f"python -m playwright install {family}"
    return "检查 PLAYWRIGHT_BROWSERS_PATH、浏览器引擎名称，或运行 spark doctor"


def diagnose_browser(cfg: Any, workdir: Path | None = None) -> dict[str, Any]:
    """Launch the configured engine and prove it can render a page.

    This is deliberately independent of the shared worker: doctor must not
    inherit a broken worker, and it must not leave a browser behind.
    """
    options = browser_options(cfg)
    family = _engine_family(options.engine)
    channel = _engine_channel(options.engine)
    result: dict[str, Any] = {
        "engine": options.engine,
        "family": family,
        "headless": True,
        "browsers_path": os.environ.get("PLAYWRIGHT_BROWSERS_PATH", ""),
        "ok": False,
    }
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:  # noqa: BLE001
        result["error"] = f"Playwright 未安装: {exc}"
        result["hint"] = "pip install 'spark-agent[browser]'"
        return result
    try:
        with sync_playwright() as playwright:
            launcher = getattr(playwright, family)
            kwargs: dict[str, Any] = {"headless": True}
            if channel:
                kwargs["channel"] = channel
            try:
                browser = launcher.launch(**kwargs)
            except Exception as first:
                if channel or family != "chromium":
                    raise first
                last: Exception = first
                for exe in _Worker._chromium_candidates():
                    try:
                        browser = launcher.launch(
                            **kwargs, executable_path=str(exe)
                        )
                        break
                    except Exception as exc:  # noqa: BLE001
                        last = exc
                else:
                    raise last
            try:
                result["version"] = getattr(browser, "version", "")
                page = browser.new_page()
                page.set_content("<title>spark browser doctor</title><p>ok</p>")
                result["title"] = page.title()
                result["ok"] = result["title"] == "spark browser doctor"
                page.close()
            finally:
                browser.close()
    except Exception as exc:  # noqa: BLE001
        result["error"] = str(exc)
        result["hint"] = browser_install_hint(options.engine, str(exc))
    return result


def live_state(workdir: Path, cfg: Any | None = None) -> dict[str, Any]:
    """Read the shared Playwright page for the sidebar live view.

    Never starts a browser just because the panel asked for state: an idle
    browser would otherwise appear on every page load.  ``active`` is false
    until the agent (or the user's address bar) opens a page.
    """
    key = str(workdir.resolve())
    with _lock:
        worker = _workers.get(key)
        revision = _revision
    configured = browser_options(cfg)
    base = {
        "home": DEFAULT_BROWSER_HOME,
        "search_engine": "bing",
        "search_url": DEFAULT_BROWSER_SEARCH,
        "revision": revision,
        "configured_engine": configured.engine,
        "configured_profile": configured.profile,
        "configured_remote": bool(configured.cdp_endpoint),
        "headless": configured.headless,
    }
    if worker is None:
        return {"active": False, **base}
    if worker._startup_error is not None:
        return {
            "active": True,
            "error": f"浏览器启动失败: {worker._startup_error}",
            **base,
            "engine": worker.options.engine,
            "profile": worker.options.profile,
            "remote": bool(worker.options.cdp_endpoint),
            "restart_required": worker.options != configured,
        }
    try:
        info = worker.call(
            lambda page: {
                "url": "" if page.url == "about:blank" else page.url,
                "title": "" if page.url == "about:blank" else _page_title(page),
                "viewport": page.viewport_size or {},
                "tabs": len(worker._pages),
            }
        )
    except Exception as exc:  # noqa: BLE001 - surface through the panel
        return {
            "active": True,
            "error": f"读取浏览器状态失败: {exc}",
            **base,
            "engine": worker.options.engine,
            "profile": worker.options.profile,
            "remote": bool(worker.options.cdp_endpoint),
            "restart_required": worker.options != configured,
        }
    return {
        "active": True,
        **info,
        **base,
        "engine": worker.options.engine,
        "profile": worker.options.profile,
        "remote": bool(worker.options.cdp_endpoint),
        "restart_required": worker.options != configured,
    }


def live_screenshot(workdir: Path) -> bytes | None:
    key = str(workdir.resolve())
    with _lock:
        worker = _workers.get(key)
    if worker is None or worker._startup_error is not None:
        return None
    try:
        data = worker.call(lambda page: page.screenshot(type="png"))
    except Exception:
        return None
    if isinstance(data, bytes):
        return data
    return None


def live_action(
    ctx: Any,
    *,
    action: str,
    x: float = 0,
    y: float = 0,
    text: str = "",
    key: str = "",
) -> dict[str, Any]:
    """Actions initiated from the sidebar viewport (not the model tool path)."""
    worker = _get_worker(ctx.sandbox.root, ctx.config)
    worker.allow_network = bool(getattr(ctx.config.agent, "network_access", True))

    def run(page: Any) -> dict[str, Any]:
        if action == "back":
            page.go_back(wait_until="domcontentloaded", timeout=15_000)
        elif action == "forward":
            page.go_forward(wait_until="domcontentloaded", timeout=15_000)
        elif action == "reload":
            page.reload(wait_until="domcontentloaded", timeout=15_000)
        elif action == "click":
            size = page.viewport_size or {"width": 1280, "height": 800}
            px = max(0, min(float(x), 1000)) / 1000 * float(size["width"])
            py = max(0, min(float(y), 1000)) / 1000 * float(size["height"])
            page.mouse.click(px, py)
        elif action == "type":
            page.keyboard.type(text)
        elif action == "key":
            page.keyboard.press(key)
        else:
            raise BrowserError(f"未知浏览器动作: {action}")
        return _snapshot(worker.active_page())

    try:
        result = worker.call(run)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"浏览器操作失败: {exc}"}
    _touch()
    return {"ok": True, **result}


def _get_worker(workdir: Path, cfg: Any | None = None) -> _Worker:
    key = str(workdir.resolve())
    options = browser_options(cfg)
    with _lock:
        worker = _workers.get(key)
        if worker is not None and worker.options != options:
            # Config changed (engine/profile/CDP). Retire the old worker so the
            # next action cannot silently keep the previous browser surface.
            worker.close()
            worker = None
            _workers.pop(key, None)
        if worker is None:
            worker = _Worker(workdir, options)
            _workers[key] = worker
        return worker


def close_worker(workdir: Path) -> bool:
    """Close the shared browser for one workdir; the next action starts fresh.

    The workbench uses this after a startup error so installing Playwright (or
    fixing the CDP endpoint) can be retried without restarting Spark.
    """
    key = str(workdir.resolve())
    with _lock:
        worker = _workers.pop(key, None)
    if worker is None:
        return False
    worker.close()
    _touch()
    return True


def _close_all() -> None:
    with _lock:
        for worker in _workers.values():
            worker.close()
        _workers.clear()
