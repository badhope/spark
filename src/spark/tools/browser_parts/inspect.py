"""Browser page insn helpers."""

from __future__ import annotations

import re
from typing import Any

from spark.models import ToolResult
from spark.tools.browser_parts.base import MAX_INTERACTIVE, MAX_TEXT, BrowserError
from spark.tools.untrusted import wrap


def _page_title(page: Any) -> str:
    try:
        return page.title()
    except Exception:
        return ""




def _settle(page: Any, timeout_ms: int = 1500) -> None:
    """Best-effort wait after navigation/actions without hanging on long-poll pages."""
    for state in ("load", "networkidle"):
        try:
            page.wait_for_load_state(state, timeout=timeout_ms)
        except Exception:
            pass
    try:
        page.wait_for_timeout(100)
    except Exception:
        pass


def _interactive(page: Any, limit: int = MAX_INTERACTIVE) -> list[dict[str, Any]]:
    """Visible controls with stable refs and enough metadata for follow-up actions.

    Refs are assigned as ``data-spark-ref`` attributes.  Actions can use
    ``[data-spark-ref="e12"]`` instead of a brittle CSS path copied from a
    generated class name.  Existing refs are preserved across snapshots so a
    model can read a snapshot, then act without another lookup.
    """
    max_items = max(1, min(int(limit), 100))
    script = """
    (maxItems) => {
      const visible = (el) => {
        const style = getComputedStyle(el);
        const rect = el.getBoundingClientRect();
        return style.display !== 'none' && style.visibility !== 'hidden'
          && style.opacity !== '0' && el.getClientRects().length > 0
          && rect.width > 1 && rect.height > 1;
      };
      const labelOf = (el) => {
        const explicit = el.getAttribute('aria-label')
          || el.getAttribute('aria-labelledby')
          || el.getAttribute('placeholder')
          || el.getAttribute('title');
        if (explicit) return explicit.trim().slice(0, 80);
        if (el.labels && el.labels.length) return el.labels[0].innerText.trim().slice(0, 80);
        return '';
      };
      const nameOf = (el) => {
        const text = (el.innerText || el.value || '').trim();
        return (labelOf(el) || text || el.getAttribute('name') || '').slice(0, 80);
      };
      const roleOf = (el) => {
        const explicit = el.getAttribute('role');
        if (explicit) return explicit;
        const tag = el.tagName.toLowerCase();
        if (tag === 'a') return 'link';
        if (tag === 'button') return 'button';
        if (tag === 'textarea') return 'textbox';
        if (tag === 'select') return 'combobox';
        if (el.isContentEditable) return 'textbox';
        if (tag === 'input') {
          const type = (el.getAttribute('type') || 'text').toLowerCase();
          if (type === 'checkbox') return 'checkbox';
          if (type === 'radio') return 'radio';
          if (type === 'submit' || type === 'button' || type === 'image') return 'button';
          if (type === 'search') return 'searchbox';
          return 'textbox';
        }
        return tag;
      };
      // A document-scoped generation prefix prevents a ref captured before
      // navigation from resolving to a different control on the new page.
      // Same-document snapshots keep the prefix and continue the sequence.
      if (!window.__sparkRefGen) {
        window.__sparkRefGen = 'r' + Math.random().toString(36).slice(2, 7);
        window.__sparkRefSeq = 0;
      }
      const gen = window.__sparkRefGen;
      let seq = Number(window.__sparkRefSeq) || 0;
      for (const el of [...document.querySelectorAll('[data-spark-ref]')]) {
        const m = new RegExp('^' + gen + '-e(\\d+)$').exec(
          el.getAttribute('data-spark-ref') || ''
        );
        if (m) seq = Math.max(seq, parseInt(m[1], 10));
      }
      const refFor = (el) => {
        const current = el.getAttribute('data-spark-ref');
        if (current) return current;
        const ref = gen + '-e' + (++seq);
        el.setAttribute('data-spark-ref', ref);
        window.__sparkRefSeq = seq;
        return ref;
      };
      const nodes = [...document.querySelectorAll(
        'a[href],button,input,textarea,select,[role="button"],[role="link"],[role="textbox"],[role="combobox"],[role="checkbox"],[role="radio"],[contenteditable="true"]'
      )]
        .filter((el) => visible(el))
        .sort((a, b) => {
          const rank = (el) => {
            const tag = el.tagName.toLowerCase();
            if (tag === 'input' || tag === 'textarea' || tag === 'select') return 0;
            if (tag === 'button') return 1;
            if (tag === 'a') return 3;
            return 2;
          };
          return rank(a) - rank(b);
        })
        .slice(0, maxItems);
      return nodes.map((el, index) => {
        const ref = refFor(el);
        const rect = el.getBoundingClientRect();
        const tag = el.tagName.toLowerCase();
        const type = (el.getAttribute('type') || '').toLowerCase();
        const isPassword = type === 'password';
        return {
          index,
          ref,
          selector: '[data-spark-ref="' + ref + '"]',
          tag,
          role: roleOf(el),
          type,
          id: el.id || '',
          name: el.getAttribute('name') || '',
          label: labelOf(el),
          text: nameOf(el),
          value: isPassword ? '***' : String(el.value || '').slice(0, 120),
          placeholder: el.getAttribute('placeholder') || '',
          href: tag === 'a' ? String(el.href || '').slice(0, 240) : '',
          checked: typeof el.checked === 'boolean' ? el.checked : undefined,
          disabled: typeof el.disabled === 'boolean' ? el.disabled : undefined,
          bbox: {
            x: Math.round(rect.x), y: Math.round(rect.y),
            width: Math.round(rect.width), height: Math.round(rect.height),
          },
        };
      });
    }
    """
    try:
        rows = page.evaluate(script, max_items)
    except Exception:
        return []
    if not isinstance(rows, list):
        return []
    return rows


def _snapshot(
    page: Any,
    *,
    max_text: int = MAX_TEXT,
    max_interactive: int = MAX_INTERACTIVE,
    frame_index: int = -1,
) -> dict[str, Any]:
    max_chars = max(500, min(int(max_text), 50_000))
    target = _frame(page, frame_index)
    try:
        text = target.locator("body").inner_text(timeout=5_000)
    except Exception:
        text = ""
    try:
        scroll = target.evaluate(
            """() => ({
              x: window.scrollX, y: window.scrollY,
              width: Math.max(document.body ? document.body.scrollWidth : 0, document.documentElement.scrollWidth),
              height: Math.max(document.body ? document.body.scrollHeight : 0, document.documentElement.scrollHeight),
            })"""
        )
    except Exception:
        scroll = {}
    try:
        frames = [
            {"index": i, "url": frame.url, "name": frame.name}
            for i, frame in enumerate(page.frames[:10])
        ]
    except Exception:
        frames = []
    title = _page_title(page)
    return {
        "url": page.url,
        "title": title,
        "viewport": page.viewport_size or {},
        "scroll": scroll,
        "frames": frames,
        "frame_index": frame_index,
        "frame_url": getattr(target, "url", page.url),
        "text": wrap(text[:max_chars]),
        "truncated": len(text) > max_chars,
        "interactive": _interactive(target, max_interactive),
    }


def _ref(value: str) -> str:
    value = (value or "").strip()
    if value and not re.fullmatch(r"[A-Za-z0-9_-]{1,80}", value):
        raise BrowserError("ref 格式无效")
    return value


def _locator(
    page: Any,
    *,
    selector: str = "",
    ref: str = "",
    role: str = "",
    name: str = "",
    text: str = "",
) -> Any:
    ref = _ref(ref)
    if ref:
        return page.locator(f'[data-spark-ref="{ref}"]').first
    if selector.strip():
        return page.locator(selector.strip()).first
    if role.strip():
        kwargs: dict[str, Any] = {"exact": False}
        if name.strip():
            kwargs["name"] = name.strip()
        return page.get_by_role(role.strip(), **kwargs).first
    if text.strip():
        return page.get_by_text(text.strip(), exact=False).first
    raise BrowserError("需要一个定位条件：ref、selector、role/name 或 text")


def _frame(page: Any, index: int = -1) -> Any:
    """Resolve -1 to the main frame and 0..N to browser_snapshot frames."""
    if index < 0:
        return page
    frames = list(page.frames)
    if index >= len(frames):
        raise BrowserError(
            f"frame_index 无效: {index}; 当前页面有 {len(frames)} 个 frame (0..{len(frames)-1})"
        )
    return frames[index]


def _network_allowed(ctx: Any) -> bool:
    return bool(getattr(ctx.config.agent, "network_access", True))


def _action_failure(label: str, exc: Exception, *, ref: str = "") -> ToolResult:
    """Return a stable, model-readable error for browser actions.

    A ref from a previous document is the most common failure after a
    navigation.  Tell the model to re-snapshot instead of letting Playwright's
    timeout text stand alone.
    """
    payload: dict[str, Any] = {"error": f"{label}: {exc}"}
    if ref:
        payload["error_type"] = "stale_or_missing_ref"
        payload["ref"] = ref
        payload["hint"] = (
            "这个 ref 已失效或不存在。页面跳转、刷新或 DOM 大改后 ref 会重新生成；"
            "先调用 browser_snapshot 获取新的 ref，再重试；不要继续猜旧 ref。"
        )
    return ToolResult(ok=False, payload=payload)
