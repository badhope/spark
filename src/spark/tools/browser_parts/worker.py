"""Browser _Worker."""

from __future__ import annotations

import os
import queue
import threading
import time
from concurrent.futures import Future
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

from spark.tools.browser_parts.base import (
    _CHROME_UA,
    BrowserError,
    BrowserOptions,
    _engine_channel,
    _engine_family,
    _is_local_file,
    _log_url,
    _page_guid,
    _profile_dir,
    validate_browser_url,
)


class _Worker:
    """A dedicated thread owning the Playwright sync API + browser."""

    def __init__(self, workdir: Path, options: BrowserOptions | None = None) -> None:
        self.workdir = workdir
        self.options = options or BrowserOptions()
        self._startup_error: Exception | None = None
        self.allow_network = True
        self._owns_browser = True
        self._owns_context = True
        self._browser: Any = None
        self._context: Any = None
        self._queue: queue.Queue[Callable[[], Any] | None] = queue.Queue()
        self._thread = threading.Thread(target=self._run, name="spark-browser", daemon=True)
        self._thread.start()
        self._closed = False
        self._pages: list[Any] = []
        self._page_guids: set[str] = set()
        self._active_index = 0
        self._console_log: list[dict[str, Any]] = []
        self._network_log: list[dict[str, Any]] = []
        self._dialog_log: list[dict[str, Any]] = []
        self._next_dialog_action = "dismiss"
        self._next_dialog_prompt = ""
        self._host_cache: dict[str, float] = {}

    def _current_url(self) -> str:
        try:
            return self.active_page().url
        except Exception:
            return ""

    def _site_rule_action(self, host: str) -> str | None:
        from spark.browser_policy import strongest_action

        return strongest_action(list(self.options.site_rules), host)

    def _guard_request(self, route: Any) -> None:
        """Re-check every request so a redirect/JS fetch cannot reach private hosts."""
        url = route.request.url
        parsed = urlparse(url)
        if parsed.scheme in {"http", "https"}:
            if not self.allow_network:
                route.abort()
                return
            host = (parsed.hostname or "").lower()
            if self._site_rule_action(host) == "deny":
                route.abort()
                return
            now = time.monotonic()
            if self._host_cache.get(host, 0) < now:
                try:
                    validate_browser_url(url, self.workdir)
                    self._host_cache[host] = now + 30
                except BrowserError:
                    route.abort()
                    return
        elif parsed.scheme == "file":
            inside, error = _is_local_file(url, self.workdir)
            if not inside or error:
                route.abort()
                return
        route.continue_()

    @staticmethod
    def _chromium_candidates() -> list[Path]:
        roots = [
            os.environ.get("PLAYWRIGHT_BROWSERS_PATH", ""),
            str(Path.home() / ".cache" / "ms-playwright"),
        ]
        candidates: list[Path] = []
        for root in roots:
            if not root:
                continue
            base = Path(root)
            if not base.is_dir():
                continue
            for item in sorted(base.glob("chromium-*"), reverse=True):
                exe = item / "chrome-linux" / "chrome"
                if exe.is_file():
                    candidates.append(exe)
        return candidates

    @classmethod
    def _launch(
        cls, launcher: Any, *, headless: bool = True, channel: str | None = None
    ) -> Any:
        kwargs: dict[str, Any] = {"headless": headless}
        if channel:
            kwargs["channel"] = channel
        try:
            return launcher.launch(**kwargs)
        except Exception as first:
            # Chrome/Edge channels point at a system browser; a failure there
            # must be reported as-is instead of silently falling back to a
            # different engine. Only the bundled Chromium gets the fallback.
            if channel:
                raise first
            # Playwright's bundled browser revision may not match the one
            # preinstalled in the container. Fall back to any Chromium binary
            # we can find.
            for exe in cls._chromium_candidates():
                try:
                    return launcher.launch(headless=headless, executable_path=str(exe))
                except Exception:
                    continue
            raise first

    def _context_kwargs(self) -> dict[str, Any]:
        kwargs: dict[str, Any] = {
            "viewport": {"width": 1280, "height": 800},
            "locale": "zh-CN",
            "color_scheme": "light",
            "timezone_id": "Asia/Shanghai",
            "accept_downloads": True,
        }
        if _engine_family(self.options.engine) == "chromium":
            # Firefox/WebKit reject a Chrome UA; let them report their real
            # identity instead of breaking sites that sniff the browser.
            kwargs["user_agent"] = _CHROME_UA
        return kwargs

    def _launch_persistent(
        self, launcher: Any, profile_dir: Path, launch_kwargs: dict[str, Any]
    ) -> Any:
        try:
            return launcher.launch_persistent_context(
                str(profile_dir), **launch_kwargs, **self._context_kwargs()
            )
        except Exception as first:
            if _engine_channel(self.options.engine):
                raise first
            for exe in self._chromium_candidates():
                try:
                    return launcher.launch_persistent_context(
                        str(profile_dir),
                        **launch_kwargs,
                        executable_path=str(exe),
                        **self._context_kwargs(),
                    )
                except Exception:
                    continue
            raise first

    def _open_browser(self) -> None:
        opts = self.options
        family = _engine_family(opts.engine)
        endpoint = opts.cdp_endpoint.strip()
        if endpoint:
            if family != "chromium":
                raise BrowserError("远程 CDP 只能连接 Chromium / Chrome / Edge")
            try:
                self._browser = self._playwright.chromium.connect_over_cdp(endpoint)
            except Exception as exc:  # noqa: BLE001 - report through call()
                raise BrowserError(f"连接 CDP 失败: {endpoint}: {exc}") from exc
            self._owns_browser = False
            contexts = list(self._browser.contexts)
            if contexts:
                # Respect the user's already-open window and tabs; creating a
                # new context would hide their logged-in session.
                self._context = contexts[0]
                self._owns_context = False
            else:
                self._context = self._browser.new_context(**self._context_kwargs())
                self._owns_context = True
            return

        launcher = getattr(self._playwright, family)
        launch_kwargs: dict[str, Any] = {"headless": bool(opts.headless)}
        channel = _engine_channel(opts.engine)
        if channel:
            launch_kwargs["channel"] = channel

        profile_dir = _profile_dir(self.workdir, opts.profile)
        if profile_dir is not None:
            profile_dir.mkdir(parents=True, exist_ok=True)
            self._context = self._launch_persistent(launcher, profile_dir, launch_kwargs)
            self._browser = getattr(self._context, "browser", None)
            self._owns_browser = True
            self._owns_context = True
            return

        self._browser = self._launch(launcher, **launch_kwargs)
        self._context = self._browser.new_context(**self._context_kwargs())
        self._owns_browser = True
        self._owns_context = True

    def _wire_page(self, page: Any) -> None:
        page.route("**/*", self._guard_request)
        page.on("console", self._on_console)
        page.on("pageerror", self._on_page_error)
        page.on("response", self._on_response)
        page.on("requestfailed", self._on_request_failed)
        page.on("dialog", self._on_dialog)

    def _on_console(self, message: Any) -> None:
        try:
            location = message.location or {}
            self._console_log.append(
                {
                    "type": message.type,
                    "text": str(message.text)[:2000],
                    "url": _log_url(str(location.get("url") or "")),
                    "line": location.get("lineNumber"),
                    "page_url": str(getattr(getattr(message, "page", None), "url", "") or ""),
                }
            )
            del self._console_log[:-300]
        except Exception:
            pass

    def _on_page_error(self, error: Any) -> None:
        try:
            self._console_log.append(
                {
                    "type": "pageerror",
                    "text": str(error)[:2000],
                    "url": "",
                    "line": None,
                    "page_url": self._current_url(),
                }
            )
            del self._console_log[:-300]
        except Exception:
            pass

    def _on_response(self, response: Any) -> None:
        try:
            request = response.request
            self._network_log.append(
                {
                    "method": request.method,
                    "url": _log_url(request.url),
                    "status": int(response.status),
                    "ok": bool(response.ok),
                    "resource_type": request.resource_type,
                    "mime": (response.headers or {}).get("content-type", "").split(";", 1)[0],
                    "page_url": str(
                        getattr(getattr(getattr(request, "frame", None), "page", None), "url", "")
                    ),
                }
            )
            del self._network_log[:-300]
        except Exception:
            pass

    def _on_request_failed(self, request: Any) -> None:
        try:
            failure = request.failure or ""
            self._network_log.append(
                {
                    "method": request.method,
                    "url": _log_url(request.url),
                    "status": 0,
                    "ok": False,
                    "resource_type": request.resource_type,
                    "error": str(failure)[:300],
                    "page_url": str(
                        getattr(getattr(getattr(request, "frame", None), "page", None), "url", "")
                    ),
                }
            )
            del self._network_log[:-300]
        except Exception:
            pass

    def _on_dialog(self, dialog: Any) -> None:
        action = self._next_dialog_action or "dismiss"
        prompt = self._next_dialog_prompt
        info: dict[str, Any] = {
            "type": getattr(dialog, "type", ""),
            "message": str(getattr(dialog, "message", ""))[:2000],
            "default_value": str(getattr(dialog, "default_value", "") or ""),
        }
        try:
            if action == "accept":
                dialog.accept(prompt or None)
            else:
                dialog.dismiss()
            info["handled"] = action
        except Exception as exc:  # noqa: BLE001
            info["handled"] = "failed"
            info["error"] = str(exc)
        self._dialog_log.append(info)
        del self._dialog_log[:-50]
        self._next_dialog_action = "dismiss"
        self._next_dialog_prompt = ""


    def _ensure_page(self, page: Any) -> None:
        guid = _page_guid(page)
        if guid in self._page_guids:
            # Playwright can surface the same page via both context.new_page()
            # and the context "page" event; do not create duplicate tabs.
            return
        self._wire_page(page)
        self._page_guids.add(guid)
        self._pages.append(page)

    def _on_page(self, page: Any) -> None:
        """Track popups/tabs opened by a click so the agent can switch to them."""
        if self._closed:
            return
        self._ensure_page(page)

    def _sync_pages(self) -> None:
        """Pick up pages opened by popups without relying on event reentrancy."""
        try:
            opened = list(self._context.pages)
        except Exception:
            return
        for page in opened:
            if _page_guid(page) in self._page_guids:
                continue
            self._wire_page(page)
            self._page_guids.add(_page_guid(page))
            self._pages.append(page)
            self._active_index = len(self._pages) - 1

    def _run(self) -> None:
        from playwright.sync_api import sync_playwright

        try:
            self._playwright = sync_playwright().start()
        except Exception as exc:  # noqa: BLE001 - report through call()
            self._startup_error = exc
            return
        try:
            self._open_browser()
        except Exception as exc:  # noqa: BLE001 - report through call()
            self._startup_error = exc
            self._playwright.stop()
            return
        self._startup_error = None
        try:
            existing = list(self._context.pages)
        except Exception:
            existing = []
        if existing:
            # Persistent profiles and remote CDP sessions can come with tabs
            # already open; reuse them instead of replacing the user's window.
            for page in existing:
                self._wire_page(page)
                self._pages.append(page)
                self._page_guids.add(_page_guid(page))
            self._active_index = len(self._pages) - 1
        else:
            self._page = self._context.new_page()
            self._wire_page(self._page)
            self._pages = [self._page]
            self._page_guids = {_page_guid(self._page)}
            self._active_index = 0
        while True:
            item = self._queue.get()
            if item is None:
                break
            try:
                item()
            except Exception:
                # Future.set_exception() is called by the caller-side wrapper,
                # the worker only needs to stay alive.
                pass
        try:
            if self._owns_context and self._context is not None:
                try:
                    self._context.close()
                except Exception:
                    pass
            if self._owns_browser and self._browser is not None:
                try:
                    self._browser.close()
                except Exception:
                    pass
        finally:
            self._playwright.stop()

    def active_page(self) -> Any:
        """Return the current tab, recreating a blank tab after all were closed."""
        self._sync_pages()
        if not self._pages:
            page = self._context.new_page()
            self._ensure_page(page)
            self._active_index = len(self._pages) - 1
        idx = max(0, min(self._active_index, len(self._pages) - 1))
        page = self._pages[idx]
        if page.is_closed():
            self._page_guids.discard(_page_guid(page))
            self._pages.pop(idx)
            if not self._pages:
                page = self._context.new_page()
                self._ensure_page(page)
            else:
                page = self._pages[min(idx, len(self._pages) - 1)]
            self._active_index = min(idx, len(self._pages) - 1)
        return page

    def call(self, fn: Callable[[Any], Any]) -> Any:
        if self._startup_error is not None:
            raise BrowserError(f"浏览器启动失败: {self._startup_error}")
        future: Future[Any] = Future()

        def run() -> None:
            try:
                future.set_result(fn(self.active_page()))
            except Exception as exc:  # noqa: BLE001 - forwarded to the caller
                future.set_exception(exc)

        self._queue.put(run)
        return future.result(timeout=45)

    def close(self) -> None:
        if self._closed:
            return
        self._closed = True
        self._queue.put(None)
