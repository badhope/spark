"""Browser navigation and interaction tools."""

from __future__ import annotations

import json
from typing import Any

from spark.models import ToolResult
from spark.tools.browser_parts.base import (
    DEFAULT_BROWSER_HOME,
    BrowserArgs,
    BrowserClickArgs,
    BrowserError,
    BrowserHistoryArgs,
    BrowserHoverArgs,
    BrowserPressArgs,
    BrowserScrollArgs,
    BrowserSearchArgs,
    BrowserSelectArgs,
    BrowserSnapshotArgs,
    BrowserTabsArgs,
    BrowserTypeArgs,
    BrowserWaitArgs,
    _page_guid,
    normalize_navigation_target,
    search_url,
    validate_browser_url,
)
from spark.tools.browser_parts.inspect import (
    _action_failure,
    _frame,
    _locator,
    _network_allowed,
    _page_title,
    _settle,
    _snapshot,
)
from spark.tools.browser_parts.live import _get_worker, _touch
from spark.tools.browser_parts.worker import _Worker
from spark.tools.untrusted import wrap


def browser_open(ctx: Any, args: BrowserArgs) -> ToolResult:
    target = args.url.strip()
    if not target:
        target = DEFAULT_BROWSER_HOME
    if not _network_allowed(ctx) and not target.startswith("file:"):
        return ToolResult(ok=False, payload={"error": "网络访问已关闭（agent.network_access=false）"})
    try:
        validate_browser_url(target, ctx.sandbox.root)
    except BrowserError as exc:
        return ToolResult(ok=False, payload={"error": str(exc)})
    worker = _get_worker(ctx.sandbox.root, ctx.config)
    worker.allow_network = _network_allowed(ctx)

    def action(page: Any) -> dict[str, Any]:
        response = page.goto(target, wait_until="domcontentloaded", timeout=30_000)
        _settle(page)
        result = _snapshot(page)
        if response is not None:
            result["status"] = response.status
        return result

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return ToolResult(ok=False, payload={"error": f"浏览器打开失败: {exc}"})
    _touch()
    return ToolResult(ok=True, payload=result)


def browser_search(ctx: Any, args: BrowserSearchArgs) -> ToolResult:
    query = args.query.strip()
    if not query:
        return ToolResult(ok=False, payload={"error": "query 不能为空"})
    if not _network_allowed(ctx):
        return ToolResult(ok=False, payload={"error": "网络访问已关闭（agent.network_access=false）"})
    target = search_url(query)
    try:
        validate_browser_url(target, ctx.sandbox.root)
    except BrowserError as exc:
        return ToolResult(ok=False, payload={"error": str(exc)})
    worker = _get_worker(ctx.sandbox.root, ctx.config)
    worker.allow_network = _network_allowed(ctx)
    max_results = max(1, min(args.max_results, 10))
    script = """
    (max) => {
      const rows = [...document.querySelectorAll('#b_results > li.b_algo, #b_results li.b_algo')]
        .slice(0, max);
      return rows.map((li, index) => {
        const a = li.querySelector('h2 a') || li.querySelector('a');
        if (!a) return null;
        const title = (a.innerText || '').trim();
        const href = a.href || '';
        const snippetEl = li.querySelector('.b_caption p, .b_snippet, .b_caption');
        return {
          index, title, url: href,
          snippet: (snippetEl ? snippetEl.innerText : '').trim().slice(0, 300),
        };
      }).filter(Boolean);
    }
    """

    def action(page: Any) -> dict[str, Any]:
        page.goto(target, wait_until="domcontentloaded", timeout=30_000)
        _settle(page)
        page.wait_for_timeout(250)
        try:
            rows = page.evaluate(script, max_results)
        except Exception:
            rows = []
        return {
            "engine": "bing",
            "query": query,
            "results": wrap(json.dumps(rows, ensure_ascii=False)),
            "count": len(rows),
            **_snapshot(page),
        }

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return ToolResult(ok=False, payload={"error": f"Bing 搜索失败: {exc}"})
    _touch()
    return ToolResult(ok=True, payload=result)


def browser_snapshot(ctx: Any, args: BrowserSnapshotArgs) -> ToolResult:
    worker = _get_worker(ctx.sandbox.root, ctx.config)
    try:
        result = worker.call(
            lambda page: _snapshot(
                page,
                max_text=max(500, min(args.max_text, 50_000)),
                max_interactive=max(1, min(args.max_interactive, 100)),
                frame_index=args.frame_index,
            )
        )
    except Exception as exc:  # noqa: BLE001
        return ToolResult(ok=False, payload={"error": f"读取页面失败: {exc}"})
    return ToolResult(ok=True, payload=result)


def browser_click(ctx: Any, args: BrowserClickArgs) -> ToolResult:
    worker = _get_worker(ctx.sandbox.root, ctx.config)

    def action(page: Any) -> dict[str, Any]:
        target = _frame(page, args.frame_index)
        loc = _locator(
            target,
            selector=args.selector,
            ref=args.ref,
            role=args.role,
            name=args.name,
            text=args.text,
        )
        loc.click(
            button=args.button if args.button in {"left", "right", "middle"} else "left",
            click_count=max(1, min(args.click_count, 3)),
            timeout=max(1000, min(args.timeout_ms, 30_000)),
            force=args.force,
        )
        page.wait_for_timeout(max(0, min(args.wait_after_ms, 3_000)))
        return _snapshot(worker.active_page(), frame_index=args.frame_index)

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return _action_failure("点击失败", exc, ref=args.ref)
    _touch()
    return ToolResult(ok=True, payload=result)


def browser_type(ctx: Any, args: BrowserTypeArgs) -> ToolResult:
    worker = _get_worker(ctx.sandbox.root, ctx.config)

    def action(page: Any) -> dict[str, Any]:
        target = _frame(page, args.frame_index)
        if args.ref or args.selector:
            field = _locator(target, selector=args.selector, ref=args.ref)
            if args.mode == "type":
                field.click(timeout=max(1000, min(args.timeout_ms, 30_000)))
                if args.clear:
                    field.press("Control+A")
                    field.press("Backspace")
                field.type(args.text, delay=50)
            else:
                field.fill(args.text, timeout=max(1000, min(args.timeout_ms, 30_000)))
            if args.submit:
                field.press("Enter")
        else:
            # Without a target, type into whatever is already focused.  This
            # mirrors a human click-then-type flow and is useful for custom
            # contenteditable editors that cannot be located reliably.
            page.keyboard.type(args.text)
            if args.submit:
                page.keyboard.press("Enter")
        page.wait_for_timeout(max(0, min(args.wait_after_ms, 3_000)))
        result = _snapshot(worker.active_page(), frame_index=args.frame_index)
        result["submitted"] = bool(args.submit)
        result["input_mode"] = args.mode
        return result

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return _action_failure("输入失败", exc, ref=args.ref)
    _touch()
    return ToolResult(ok=True, payload=result)


def browser_press(ctx: Any, args: BrowserPressArgs) -> ToolResult:
    if not args.key.strip():
        return ToolResult(ok=False, payload={"error": "key 不能为空"})
    worker = _get_worker(ctx.sandbox.root, ctx.config)

    def action(page: Any) -> dict[str, Any]:
        frame = _frame(page, args.frame_index)
        if args.ref or args.selector:
            target = _locator(frame, selector=args.selector, ref=args.ref)
            target.focus(timeout=max(1000, min(args.timeout_ms, 30_000)))
            for _ in range(max(1, min(args.repeat, 20))):
                target.press(args.key)
        else:
            for _ in range(max(1, min(args.repeat, 20))):
                page.keyboard.press(args.key)
        page.wait_for_timeout(150)
        return _snapshot(worker.active_page(), frame_index=args.frame_index)

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return _action_failure("按键失败", exc, ref=args.ref)
    _touch()
    return ToolResult(ok=True, payload=result)


def browser_hover(ctx: Any, args: BrowserHoverArgs) -> ToolResult:
    worker = _get_worker(ctx.sandbox.root, ctx.config)

    def action(page: Any) -> dict[str, Any]:
        frame = _frame(page, args.frame_index)
        target = _locator(frame, selector=args.selector, ref=args.ref)
        target.hover(timeout=max(1000, min(args.timeout_ms, 30_000)))
        page.wait_for_timeout(200)
        return _snapshot(worker.active_page(), frame_index=args.frame_index)

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return _action_failure("悬停失败", exc, ref=args.ref)
    _touch()
    return ToolResult(ok=True, payload=result)


def browser_select(ctx: Any, args: BrowserSelectArgs) -> ToolResult:
    if not (args.value or args.label or args.index >= 0):
        return ToolResult(ok=False, payload={"error": "需要 value、label 或 index"})
    worker = _get_worker(ctx.sandbox.root, ctx.config)

    def action(page: Any) -> dict[str, Any]:
        frame = _frame(page, args.frame_index)
        target = _locator(frame, selector=args.selector, ref=args.ref)
        kwargs: dict[str, Any] = {}
        if args.value:
            kwargs["value"] = args.value
        elif args.label:
            kwargs["label"] = args.label
        else:
            kwargs["index"] = args.index
        target.select_option(**kwargs, timeout=max(1000, min(args.timeout_ms, 30_000)))
        page.wait_for_timeout(150)
        return _snapshot(worker.active_page(), frame_index=args.frame_index)

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return _action_failure("选择失败", exc, ref=args.ref)
    _touch()
    return ToolResult(ok=True, payload=result)


def browser_scroll(ctx: Any, args: BrowserScrollArgs) -> ToolResult:
    worker = _get_worker(ctx.sandbox.root, ctx.config)

    def action(page: Any) -> dict[str, Any]:
        frame = _frame(page, args.frame_index)
        if args.ref or args.selector:
            target = _locator(frame, selector=args.selector, ref=args.ref)
            target.scroll_into_view_if_needed(timeout=10_000)
        elif args.to == "top":
            frame.evaluate("() => window.scrollTo(0, 0)")
        elif args.to == "bottom":
            frame.evaluate("() => window.scrollTo(0, Math.max(document.body.scrollHeight, document.documentElement.scrollHeight))")
        else:
            frame.evaluate(
                "(delta) => window.scrollBy(delta.x, delta.y)",
                {"x": args.delta_x, "y": args.delta_y},
            )
        page.wait_for_timeout(150)
        return _snapshot(worker.active_page(), frame_index=args.frame_index)

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return _action_failure("滚动失败", exc, ref=args.ref)
    _touch()
    return ToolResult(ok=True, payload=result)


def browser_history(ctx: Any, args: BrowserHistoryArgs) -> ToolResult:
    worker = _get_worker(ctx.sandbox.root, ctx.config)

    def action(page: Any) -> dict[str, Any]:
        timeout = max(1000, min(args.timeout_ms, 30_000))
        if args.action == "back":
            page.go_back(wait_until="domcontentloaded", timeout=timeout)
        elif args.action == "forward":
            page.go_forward(wait_until="domcontentloaded", timeout=timeout)
        else:
            page.reload(wait_until="domcontentloaded", timeout=timeout)
        _settle(page)
        return _snapshot(worker.active_page())

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return ToolResult(ok=False, payload={"error": f"历史操作失败: {exc}"})
    _touch()
    return ToolResult(ok=True, payload=result)


def _tabs(worker: _Worker) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for index, page in enumerate(worker._pages):
        try:
            if page.is_closed():
                continue
            rows.append(
                {
                    "index": index,
                    "url": "" if page.url == "about:blank" else page.url,
                    "title": "" if page.url == "about:blank" else _page_title(page),
                    "active": index == worker._active_index,
                }
            )
        except Exception:
            continue
    return rows


def browser_tabs(ctx: Any, args: BrowserTabsArgs) -> ToolResult:
    worker = _get_worker(ctx.sandbox.root, ctx.config)
    action = args.action
    index = args.index

    def run(_page: Any) -> dict[str, Any]:
        if action == "list":
            return {"tabs": _tabs(worker), **_snapshot(worker.active_page())}
        if action == "new":
            page = worker._context.new_page()
            worker._ensure_page(page)
            worker._active_index = len(worker._pages) - 1
            if args.url.strip():
                target = normalize_navigation_target(args.url)
                validate_browser_url(target, ctx.sandbox.root)
                page.goto(target, wait_until="domcontentloaded", timeout=30_000)
                _settle(page)
            elif _network_allowed(ctx):
                page.goto(DEFAULT_BROWSER_HOME, wait_until="domcontentloaded", timeout=30_000)
                _settle(page)
            return {"tabs": _tabs(worker), **_snapshot(worker.active_page())}
        if action == "select":
            if index < 0 or index >= len(worker._pages):
                raise BrowserError(f"标签页索引无效: {index}")
            worker._active_index = index
            return {"tabs": _tabs(worker), **_snapshot(worker.active_page())}
        if action == "close":
            if index < 0 or index >= len(worker._pages):
                raise BrowserError(f"标签页索引无效: {index}")
            old = worker._pages[index]
            worker._page_guids.discard(_page_guid(old))
            old.close()
            worker._pages.pop(index)
            if not worker._pages:
                page = worker._context.new_page()
                worker._ensure_page(page)
            worker._active_index = min(index, len(worker._pages) - 1)
            return {"tabs": _tabs(worker), **_snapshot(worker.active_page())}
        raise BrowserError(f"未知标签页动作: {action}")

    try:
        result = worker.call(run)
    except Exception as exc:  # noqa: BLE001
        return ToolResult(ok=False, payload={"error": f"标签页操作失败: {exc}"})
    _touch()
    return ToolResult(ok=True, payload=result)


def browser_wait(ctx: Any, args: BrowserWaitArgs) -> ToolResult:
    worker = _get_worker(ctx.sandbox.root, ctx.config)

    def action(page: Any) -> dict[str, Any]:
        timeout = max(1000, min(args.timeout_ms, 30_000))
        frame = _frame(page, args.frame_index)
        if args.selector.strip():
            frame.locator(args.selector.strip()).first.wait_for(state=args.state, timeout=timeout)
        elif args.text.strip():
            frame.get_by_text(args.text.strip(), exact=False).first.wait_for(
                state=args.state, timeout=timeout
            )
        elif args.url_contains.strip():
            page.wait_for_url(f"**{args.url_contains.strip()}**", timeout=timeout)
        else:
            page.wait_for_timeout(max(0, min(int(args.seconds * 1000), 30_000)))
        return _snapshot(worker.active_page(), frame_index=args.frame_index)

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return ToolResult(ok=False, payload={"error": f"等待失败: {exc}"})
    _touch()
    return ToolResult(ok=True, payload=result)
