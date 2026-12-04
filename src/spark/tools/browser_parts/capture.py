"""Browser screenshot, trace and diagnostic tools."""

from __future__ import annotations

import base64
import json
import re
import time
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urljoin, urlparse

from spark.models import ToolResult
from spark.tools.browser_parts.base import (
    BROWSER_DIR,
    BrowserConsoleArgs,
    BrowserDialogArgs,
    BrowserDownloadArgs,
    BrowserError,
    BrowserEvalArgs,
    BrowserFileUploadArgs,
    BrowserMetricsArgs,
    BrowserNetworkArgs,
    BrowserPDFArgs,
    BrowserScreenshotArgs,
    BrowserTraceArgs,
    BrowserViewportArgs,
    _engine_family,
    validate_browser_url,
)
from spark.tools.browser_parts.inspect import (
    _action_failure,
    _frame,
    _locator,
    _snapshot,
)
from spark.tools.browser_parts.live import _get_worker, _touch
from spark.tools.untrusted import wrap


def browser_screenshot(ctx: Any, args: BrowserScreenshotArgs) -> ToolResult:
    worker = _get_worker(ctx.sandbox.root, ctx.config)
    out_dir = ctx.sandbox.root / BROWSER_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = "".join(ch for ch in args.name if ch.isalnum() or ch in "-_") or "shot"
    target_path = out_dir / f"{name}-{stamp}.png"
    try:
        def action(page: Any) -> bytes:
            if args.ref or args.selector:
                frame = _frame(page, args.frame_index)
                target = _locator(frame, selector=args.selector, ref=args.ref)
                return target.screenshot(timeout=10_000)
            return page.screenshot(full_page=args.full_page)

        data = worker.call(action)
        if isinstance(data, bytes):
            target_path.write_bytes(data)
        else:
            target_path.write_bytes(base64.b64decode(data))
    except Exception as exc:  # noqa: BLE001
        return _action_failure("截图失败", exc, ref=args.ref)
    try:
        rel = target_path.relative_to(ctx.sandbox.root).as_posix()
    except ValueError:
        rel = str(target_path)
    _touch()
    return ToolResult(
        ok=True,
        payload={
            "path": rel,
            "bytes": target_path.stat().st_size,
            "full_page": args.full_page and not (args.ref or args.selector),
            "element": bool(args.ref or args.selector),
        },
    )


def browser_viewport(ctx: Any, args: BrowserViewportArgs) -> ToolResult:
    worker = _get_worker(ctx.sandbox.root, ctx.config)
    width = max(320, min(args.width, 3840))
    height = max(240, min(args.height, 2160))

    def action(page: Any) -> dict[str, Any]:
        page.set_viewport_size({"width": width, "height": height})
        return _snapshot(page)

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return ToolResult(ok=False, payload={"error": f"设置视口失败: {exc}"})
    _touch()
    return ToolResult(ok=True, payload=result)


def browser_eval(ctx: Any, args: BrowserEvalArgs) -> ToolResult:
    expression = args.expression.strip()
    if not expression:
        return ToolResult(ok=False, payload={"error": "expression 不能为空"})
    worker = _get_worker(ctx.sandbox.root, ctx.config)
    max_chars = max(500, min(args.max_chars, 50_000))

    def action(page: Any) -> dict[str, Any]:
        value = _frame(page, args.frame_index).evaluate(expression)
        try:
            text = json.dumps(value, ensure_ascii=False, default=str)
        except Exception:
            text = str(value)
        return {
            "result": wrap(text[:max_chars]),
            "chars": len(text),
            "truncated": len(text) > max_chars,
        }

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return ToolResult(ok=False, payload={"error": f"执行 JS 失败: {exc}"})
    _touch()
    return ToolResult(ok=True, payload=result)


def browser_trace_start(ctx: Any, args: BrowserTraceArgs) -> ToolResult:
    """Start a Playwright trace (screenshots, DOM snapshots, sources)."""
    worker = _get_worker(ctx.sandbox.root, ctx.config)

    def action(page: Any) -> dict[str, Any]:
        page.context.tracing.start(
            screenshots=True, snapshots=True, sources=True
        )
        return {"started": True, "engine": worker.options.engine}

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return ToolResult(ok=False, payload={"error": f"启动 trace 失败: {exc}"})
    return ToolResult(ok=True, payload=result)


def browser_trace_stop(ctx: Any, args: BrowserTraceArgs) -> ToolResult:
    """Stop the active trace and save a zip under .spark/browser/traces."""
    worker = _get_worker(ctx.sandbox.root, ctx.config)
    name = _safe_filename(args.name, "trace")
    rel = BROWSER_DIR / "traces" / f"{name}-{int(time.time())}.zip"
    out = ctx.sandbox.root / rel
    out.parent.mkdir(parents=True, exist_ok=True)

    def action(page: Any) -> dict[str, Any]:
        page.context.tracing.stop(path=str(out))
        return {
            "path": str(rel).replace("\\", "/"),
            "bytes": out.stat().st_size if out.is_file() else 0,
            "engine": worker.options.engine,
        }

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return ToolResult(ok=False, payload={"error": f"停止 trace 失败: {exc}"})
    if not out.is_file() or out.stat().st_size == 0:
        return ToolResult(ok=False, payload={"error": "trace 文件为空或未生成"})
    return ToolResult(ok=True, payload=result)


def browser_metrics(ctx: Any, args: BrowserMetricsArgs | None = None) -> ToolResult:
    """Read Chromium DevTools performance metrics for the current page."""
    worker = _get_worker(ctx.sandbox.root, ctx.config)
    if _engine_family(worker.options.engine) != "chromium":
        return ToolResult(
            ok=False,
            payload={
                "error": "performance metrics 仅 Chromium / Chrome / Edge 支持",
                "engine": worker.options.engine,
            },
        )

    def action(page: Any) -> dict[str, Any]:
        session = page.context.new_cdp_session(page)
        try:
            session.send("Performance.enable")
            rows = session.send("Performance.getMetrics") or {}
        finally:
            try:
                session.detach()
            except Exception:
                pass
        metrics = {
            str(item.get("name")): item.get("value")
            for item in (rows.get("metrics") or [])
            if item.get("name")
        }
        return {"metrics": metrics, "url": page.url}

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return ToolResult(ok=False, payload={"error": f"读取性能指标失败: {exc}"})
    return ToolResult(ok=True, payload=result)


def browser_file_upload(ctx: Any, args: BrowserFileUploadArgs) -> ToolResult:
    if not (args.ref or args.selector):
        return ToolResult(ok=False, payload={"error": "需要 ref 或 selector 定位文件输入框"})
    try:
        path = ctx.sandbox.resolve(args.path)
    except Exception as exc:  # noqa: BLE001
        return ToolResult(ok=False, payload={"error": f"文件路径不可用: {exc}"})
    if not path.is_file():
        return ToolResult(ok=False, payload={"error": f"文件不存在: {path}"})
    worker = _get_worker(ctx.sandbox.root, ctx.config)

    def action(page: Any) -> dict[str, Any]:
        frame = _frame(page, args.frame_index)
        target = _locator(frame, selector=args.selector, ref=args.ref)
        target.set_input_files(str(path), timeout=15_000)
        page.wait_for_timeout(200)
        return _snapshot(worker.active_page(), frame_index=args.frame_index)

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return _action_failure("上传文件失败", exc, ref=args.ref)
    _touch()
    return ToolResult(ok=True, payload=result)

def _safe_filename(name: str, fallback: str = "download") -> str:
    base = Path((name or "").strip()).name
    cleaned = "".join(ch for ch in base if ch.isalnum() or ch in "-_.() ")
    cleaned = cleaned.strip(" .")
    return cleaned[:120] or fallback


def browser_download(ctx: Any, args: BrowserDownloadArgs) -> ToolResult:
    """Save a browser download or a cookie-authenticated direct response."""
    worker = _get_worker(ctx.sandbox.root, ctx.config)
    out_dir = ctx.sandbox.root / BROWSER_DIR / "downloads"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    requested = _safe_filename(args.name) if args.name else ""

    try:
        def action(page: Any) -> dict[str, Any]:
            suggested = ""
            if args.url.strip():
                target = args.url.strip()
                timeout = max(1000, min(args.timeout_ms, 60_000))
                response = None
                current = target
                for _ in range(5):
                    validate_browser_url(current, ctx.sandbox.root)
                    response = page.request.get(current, timeout=timeout, max_redirects=0)
                    if 300 <= response.status < 400:
                        location = (response.headers or {}).get("location", "")
                        if not location:
                            raise BrowserError(f"下载重定向缺少 Location: HTTP {response.status}")
                        current = urljoin(current, location)
                        continue
                    break
                if response is None:
                    raise BrowserError("下载请求没有响应")
                if response.status >= 400:
                    raise BrowserError(f"下载请求返回 HTTP {response.status}")
                body = response.body()
                if len(body) > 100 * 1024 * 1024:
                    raise BrowserError("下载内容超过 100 MB，拒绝写入")
                disposition = (response.headers or {}).get("content-disposition", "")
                match = re.search(r'filename\*?=(?:UTF-8\'\')?"([^";]+)"', disposition, re.I)
                if match:
                    suggested = unquote(match.group(1))
                if not suggested:
                    suggested = unquote(urlparse(current).path.rsplit("/", 1)[-1]) or "download.bin"
                filename = requested or _safe_filename(suggested, "download.bin")
                path = out_dir / f"{stamp}-{filename}"
                path.write_bytes(body)
                return {
                    "path": path.relative_to(ctx.sandbox.root).as_posix(),
                    "bytes": len(body),
                    "filename": filename,
                    "suggested": suggested,
                    "source": "url",
                }

            if not (args.ref or args.selector):
                raise BrowserError("需要 url，或 ref/selector 指向可下载的链接/按钮")
            loc = _locator(page, selector=args.selector, ref=args.ref)
            with page.expect_download(timeout=max(1000, min(args.timeout_ms, 120_000))) as info:
                loc.click(timeout=max(1000, min(args.timeout_ms, 60_000)))
            download = info.value
            suggested = download.suggested_filename or "download.bin"
            filename = requested or _safe_filename(suggested, "download.bin")
            path = out_dir / f"{stamp}-{filename}"
            download.save_as(str(path))
            return {
                "path": path.relative_to(ctx.sandbox.root).as_posix(),
                "bytes": path.stat().st_size,
                "filename": filename,
                "suggested": suggested,
                "source": "click",
            }

        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return _action_failure("下载失败", exc, ref=args.ref)
    _touch()
    return ToolResult(ok=True, payload=result)


def browser_pdf(ctx: Any, args: BrowserPDFArgs) -> ToolResult:
    worker = _get_worker(ctx.sandbox.root, ctx.config)
    out_dir = ctx.sandbox.root / BROWSER_DIR / "pdf"
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    name = _safe_filename(args.name, "page")
    target_path = out_dir / f"{name}-{stamp}.pdf"

    def action(page: Any) -> bytes:
        return page.pdf(
            landscape=bool(args.landscape),
            print_background=bool(args.print_background),
            format="A4",
        )

    try:
        data = worker.call(action)
        if not isinstance(data, bytes):
            raise BrowserError("PDF 生成未返回字节流")
        target_path.write_bytes(data)
    except Exception as exc:  # noqa: BLE001
        return ToolResult(ok=False, payload={"error": f"PDF 生成失败: {exc}"})
    _touch()
    return ToolResult(
        ok=True,
        payload={
            "path": target_path.relative_to(ctx.sandbox.root).as_posix(),
            "bytes": target_path.stat().st_size,
            "landscape": bool(args.landscape),
            "print_background": bool(args.print_background),
        },
    )


def browser_console(ctx: Any, args: BrowserConsoleArgs) -> ToolResult:
    worker = _get_worker(ctx.sandbox.root, ctx.config)
    limit = max(1, min(args.max_items, 200))
    level = args.level.strip().lower()
    contains = args.contains.strip().lower()

    def action(_page: Any) -> dict[str, Any]:
        active_url = worker._current_url()
        rows = [row for row in worker._console_log if row.get("page_url") == active_url]
        other_count = len(worker._console_log) - len(rows)
        if level:
            rows = [row for row in rows if str(row.get("type", "")).lower() == level]
        if contains:
            rows = [row for row in rows if contains in str(row.get("text", "")).lower()]
        selected = rows[-limit:]
        for row in selected:
            row["text"] = wrap(str(row.get("text", "")))
        if args.clear:
            worker._console_log.clear()
        return {
            "messages": selected,
            "count": len(selected),
            "page_url": active_url,
            "other_page_messages": other_count,
            "total_before_clear": len(rows),
        }

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return ToolResult(ok=False, payload={"error": f"读取控制台失败: {exc}"})
    return ToolResult(ok=True, payload=result)


def browser_network(ctx: Any, args: BrowserNetworkArgs) -> ToolResult:
    worker = _get_worker(ctx.sandbox.root, ctx.config)
    limit = max(1, min(args.max_items, 200))
    contains = args.contains.strip().lower()

    def action(_page: Any) -> dict[str, Any]:
        active_url = worker._current_url()
        rows = [row for row in worker._network_log if row.get("page_url") == active_url]
        other_count = len(worker._network_log) - len(rows)
        if args.failed_only:
            rows = [row for row in rows if not row.get("ok")]
        if contains:
            rows = [row for row in rows if contains in str(row.get("url", "")).lower()]
        selected = rows[-limit:]
        if args.clear:
            worker._network_log.clear()
        return {
            "requests": selected,
            "count": len(selected),
            "page_url": active_url,
            "other_page_requests": other_count,
            "total_before_clear": len(rows),
            "note": "URL 已去掉 query string，避免泄露令牌；默认只返回当前页面",
        }

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return ToolResult(ok=False, payload={"error": f"读取网络日志失败: {exc}"})
    return ToolResult(ok=True, payload=result)


def browser_dialog(ctx: Any, args: BrowserDialogArgs) -> ToolResult:
    """Inspect recent dialogs, or arm accept/dismiss for the next dialog."""
    worker = _get_worker(ctx.sandbox.root, ctx.config)

    def action(_page: Any) -> dict[str, Any]:
        if args.action == "status":
            return {
                "dialogs": list(worker._dialog_log)[-20:],
                "count": len(worker._dialog_log),
                "next_action": worker._next_dialog_action,
                "note": "默认 auto-dismiss；要接受 confirm/prompt，先 action=accept 再触发。",
            }
        worker._next_dialog_action = args.action
        worker._next_dialog_prompt = args.prompt_text
        return {
            "armed": args.action,
            "prompt_text": args.prompt_text if args.action == "accept" else "",
            "note": "已武装下一次 dialog；现在触发点击/回车，再调用 action=status 查看结果。",
        }

    try:
        result = worker.call(action)
    except Exception as exc:  # noqa: BLE001
        return ToolResult(ok=False, payload={"error": f"对话框操作失败: {exc}"})
    _touch()
    return ToolResult(ok=True, payload=result)
