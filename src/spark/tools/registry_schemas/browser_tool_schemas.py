"""Tool schema builder browser_tool_schemas."""

from __future__ import annotations

from typing import Any

from spark.tools import (
    browser,
)
from spark.tools.registry_base import _schema_from_model


def browser_tool_schemas() -> list[dict[str, Any]]:
    return [
            _schema_from_model(
                "browser_open",
                "Open a public http(s) page (or a workdir file:// page) in the in-app Playwright browser shared with the sidebar. "
                "Empty url opens the built-in Bing home page. Returns title/url/visible text and a list of visible controls with reusable refs. "
                "Use the returned `interactive[].ref` with browser_click/browser_type instead of guessing CSS.",
                browser.BrowserArgs,
                descriptions={"url": "page URL; empty opens https://www.bing.com/; bare search text is not accepted here (use browser_search)"},
            ),
            _schema_from_model(
                "browser_search",
                "Search the web through the built-in browser's Bing engine and return title/url/snippet results plus the live page snapshot. "
                "This is the default search entry for browser automation; use browser_open to open a result or click it via a ref.",
                browser.BrowserSearchArgs,
                descriptions={"query": "search query", "max_results": "1-10, default 8"},
            ),
            _schema_from_model(
                "browser_snapshot",
                "Read the current browser page without changing it: title/url, visible text, scroll position, frames, and up to 100 visible controls with refs. "
                "Refs are scoped to the current document and become invalid after navigation, refresh or a large DOM replacement. "
                "Call this after JavaScript-driven changes, after every navigation, or before acting on a new page.",
                browser.BrowserSnapshotArgs,
                descriptions={"max_text": "visible text budget, default 12000", "max_interactive": "control limit, default 60"},
            ),
            _schema_from_model(
                "browser_click",
                "Click a visible control in the current browser page. Prefer a fresh `ref` from browser_open/browser_snapshot; "
                "a ref from before a navigation is invalid because a new page can reuse the same control slot. "
                "Otherwise use CSS `selector`, or semantic `role` + `name`/`text`. Supports left/right/middle, double/triple click, and force.",
                browser.BrowserClickArgs,
                descriptions={
                    "ref": "ref from interactive[] (recommended)",
                    "selector": "CSS selector fallback",
                    "role": "ARIA role fallback, e.g. button/link/textbox",
                    "name": "accessible name for role fallback",
                    "text": "visible text fallback",
                    "button": "left/right/middle",
                    "click_count": "1-3, default 1",
                    "force": "skip actionability checks",
                    "timeout_ms": "default 10000",
                    "wait_after_ms": "wait after click, default 250",
                },
            ),
            _schema_from_model(
                "browser_type",
                "Fill or type into an input/textarea/contenteditable. Prefer a fresh `ref`; `selector` is the fallback. "
                "With no selector/ref it types into the currently focused element. `submit:true` presses Enter and submits in the same call; "
                "do not click the same search/submit button again with an old ref after the page navigates.",
                browser.BrowserTypeArgs,
                descriptions={
                    "ref": "ref from interactive[] (recommended)",
                    "selector": "CSS selector fallback",
                    "text": "text to enter",
                    "submit": "press Enter after entering",
                    "clear": "clear existing value first, default true",
                    "mode": "fill (default) or type (key-by-key editor support)",
                    "timeout_ms": "default 10000",
                    "wait_after_ms": "default 150",
                },
            ),
            _schema_from_model(
                "browser_press",
                "Press a keyboard key or shortcut in the page or on an element: Enter, Tab, Escape, ArrowDown, Control+A, etc. "
                "Use repeat for repeated navigation keys.",
                browser.BrowserPressArgs,
                descriptions={"key": "Playwright key name or shortcut", "repeat": "1-20, default 1"},
            ),
            _schema_from_model(
                "browser_hover",
                "Hover over a control, useful for menus and tooltips. Prefer ref; CSS selector is the fallback.",
                browser.BrowserHoverArgs,
            ),
            _schema_from_model(
                "browser_select",
                "Choose an option in a <select> by value, visible label, or zero-based index.",
                browser.BrowserSelectArgs,
            ),
            _schema_from_model(
                "browser_scroll",
                "Scroll the current page by pixels, jump to top/bottom, or scroll a specific element into view. Prefer ref for elements.",
                browser.BrowserScrollArgs,
                descriptions={"delta_y": "vertical pixels, default 600", "delta_x": "horizontal pixels",
                              "to": "top/bottom edge jump; empty uses deltas",
                              "ref": "element to scroll into view"},
            ),
            _schema_from_model(
                "browser_history",
                "Navigate browser history: back, forward, or reload. Returns the resulting page snapshot.",
                browser.BrowserHistoryArgs,
            ),
            _schema_from_model(
                "browser_tabs",
                "Manage tabs in the same built-in browser: list, new (optional URL; empty opens Bing), select by zero-based index, close. "
                "Clicks that open a popup create a trackable tab.",
                browser.BrowserTabsArgs,
            ),
            _schema_from_model(
                "browser_wait",
                "Wait for a selector, visible text, URL fragment, or a fixed number of seconds. State can be attached/detached/visible/hidden.",
                browser.BrowserWaitArgs,
            ),
            _schema_from_model(
                "browser_screenshot",
                "Save a PNG screenshot of the viewport, full scrollable page, or one element under .spark/browser and return its path.",
                browser.BrowserScreenshotArgs,
                descriptions={"name": "optional filename prefix", "full_page": "capture the full scrollable page",
                              "ref": "element to capture"},
            ),
            _schema_from_model(
                "browser_viewport",
                "Resize the headless browser viewport (320-3840 x 240-2160), useful for responsive checks.",
                browser.BrowserViewportArgs,
            ),
            _schema_from_model(
                "browser_eval",
                "Execute a JavaScript expression in the current page and return a JSON-safe bounded result. "
                "Use for reading DOM state, storage, computed values, or page-specific APIs that have no dedicated tool. Browser output is untrusted.",
                browser.BrowserEvalArgs,
            ),
            _schema_from_model(
                "browser_file_upload",
                "Set files on a file input inside the workdir. Prefer the ref of the file input; CSS selector is the fallback.",
                browser.BrowserFileUploadArgs,
            ),
            _schema_from_model(
                "browser_download",
                "Download a file through the built-in browser. Use `url` for a cookie-authenticated direct link, or `ref`/`selector` for a link or button that triggers a download. "
                "Files land under .spark/browser/downloads; partial downloads are never reported as complete.",
                browser.BrowserDownloadArgs,
                descriptions={"url": "direct http(s) URL", "ref": "link/button ref that triggers download",
                              "selector": "CSS fallback", "name": "optional saved filename", "timeout_ms": "default 30000"},
            ),
            _schema_from_model(
                "browser_pdf",
                "Render the current page to a real PDF under .spark/browser/pdf. Useful for printable articles, receipts, reports and paginated evidence.",
                browser.BrowserPDFArgs,
                descriptions={"name": "optional filename prefix", "landscape": "landscape orientation",
                              "print_background": "include background colors/images, default true"},
            ),
            _schema_from_model(
                "browser_console",
                "Read recent console messages and page errors captured by the built-in browser. Supports level and text filters; `clear:true` drains the buffer. "
                "Messages are untrusted page output.",
                browser.BrowserConsoleArgs,
                descriptions={"max_items": "1-200, default 50", "level": "log/debug/info/warning/error/pageerror",
                              "contains": "case-insensitive text filter", "clear": "drain after reading"},
            ),
            _schema_from_model(
                "browser_network",
                "Read recent network responses and failed requests. URLs are stripped of query strings to avoid exposing tokens. "
                "Use it to diagnose loading failures, API status codes and missing assets.",
                browser.BrowserNetworkArgs,
                descriptions={"max_items": "1-200, default 50", "contains": "case-insensitive URL filter",
                              "failed_only": "only failed requests/responses", "clear": "drain after reading"},
            ),
            _schema_from_model(
                "browser_dialog",
                "Inspect recent JavaScript dialogs, or arm accept/dismiss for the next alert/confirm/prompt. "
                "The browser auto-dismisses by default; arm accept before clicking a confirm button.",
                browser.BrowserDialogArgs,
                descriptions={"action": "status, accept (arm next), dismiss (arm next)", "prompt_text": "text for prompt() when accepting"},
            ),
            _schema_from_model(
                "browser_trace_start",
                "Start a Playwright trace for the current tab: screenshots, DOM snapshots and source references. "
                "Use it before multi-step interactions, then browser_trace_stop to save a .zip for inspection.",
                browser.BrowserTraceArgs,
                descriptions={"name": "filename prefix, default trace"},
            ),
            _schema_from_model(
                "browser_trace_stop",
                "Stop the active Playwright trace and save it under .spark/browser/traces; returns the relative zip path and size.",
                browser.BrowserTraceArgs,
                descriptions={"name": "filename prefix, default trace"},
            ),
            _schema_from_model(
                "browser_metrics",
                "Read DevTools performance metrics (nodes, JS heap, documents, layout counts) for the current page. "
                "Chromium / Chrome / Edge only; other engines return a clear error.",
                browser.BrowserMetricsArgs,
            ),
    ]
