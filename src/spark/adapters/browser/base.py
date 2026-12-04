"""Optional Playwright browser tools.

Playwright is a *dev/browser extra*, not a core dependency. Each workdir gets
one background thread that owns a sync Playwright session; tool handlers stay
synchronous and never block the agent loop on browser startup. URLs are checked
before navigation: public http(s) only, or ``file://`` paths inside the workdir
for local test pages.

The same worker also serves the workbench sidebar.  The browser defaults to
Bing for the home page and for bare-text searches, so opening the built-in
browser and asking for a web search use the same engine.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote_plus, unquote, urlparse

from pydantic import BaseModel

from spark.browser_policy import (
    SiteRule,
    parse_site_rules,
)

BROWSER_DIR = Path(".spark") / "browser"
MAX_TEXT = 8000
MAX_INTERACTIVE = 60
DEFAULT_BROWSER_HOME = "https://www.bing.com/"
DEFAULT_BROWSER_SEARCH = "https://www.bing.com/search?q="
_SEARCH_SUFFIX = "&setlang=zh-Hans"


class BrowserArgs(BaseModel):
    #: Empty opens the built-in home page (Bing).
    url: str = ""


class BrowserSearchArgs(BaseModel):
    query: str
    max_results: int = 8


class BrowserSnapshotArgs(BaseModel):
    max_text: int = 12000
    max_interactive: int = 60
    #: -1 = main page; 0..N = entry in browser_snapshot frames
    frame_index: int = -1


class BrowserClickArgs(BaseModel):
    selector: str = ""
    #: Prefer the ``ref`` returned by browser_open / browser_snapshot.
    ref: str = ""
    #: Optional semantic fallback instead of CSS: role + accessible name.
    role: str = ""
    name: str = ""
    #: Optional visible-text fallback.  Tried after role/name.
    text: str = ""
    button: str = "left"
    click_count: int = 1
    force: bool = False
    timeout_ms: int = 10000
    wait_after_ms: int = 250
    #: -1 = main page; 0..N = entry in browser_snapshot frames
    frame_index: int = -1


class BrowserTypeArgs(BaseModel):
    selector: str = ""
    ref: str = ""
    text: str
    submit: bool = False
    clear: bool = True
    #: ``fill`` (default, fast) or ``type`` (key-by-key, better for editors).
    mode: Literal["fill", "type"] = "fill"
    timeout_ms: int = 10000
    wait_after_ms: int = 150
    #: -1 = main page; 0..N = entry in browser_snapshot frames
    frame_index: int = -1


class BrowserPressArgs(BaseModel):
    key: str
    selector: str = ""
    ref: str = ""
    repeat: int = 1
    timeout_ms: int = 10000
    #: -1 = main page; 0..N = entry in browser_snapshot frames
    frame_index: int = -1


class BrowserHoverArgs(BaseModel):
    selector: str = ""
    ref: str = ""
    timeout_ms: int = 10000
    #: -1 = main page; 0..N = entry in browser_snapshot frames
    frame_index: int = -1


class BrowserSelectArgs(BaseModel):
    selector: str = ""
    ref: str = ""
    value: str = ""
    label: str = ""
    index: int = -1
    timeout_ms: int = 10000
    #: -1 = main page; 0..N = entry in browser_snapshot frames
    frame_index: int = -1


class BrowserScrollArgs(BaseModel):
    delta_y: int = 600
    delta_x: int = 0
    #: Optional element to scroll into view instead of a pixel delta.
    selector: str = ""
    ref: str = ""
    #: ``top`` / ``bottom`` jump to an edge; empty uses the pixel delta.
    to: str = ""
    #: -1 = main page; 0..N = entry in browser_snapshot frames
    frame_index: int = -1


class BrowserHistoryArgs(BaseModel):
    action: Literal["back", "forward", "reload"] = "back"
    timeout_ms: int = 15000


class BrowserTabsArgs(BaseModel):
    action: Literal["list", "new", "select", "close"] = "list"
    index: int = -1
    url: str = ""


class BrowserWaitArgs(BaseModel):
    selector: str = ""
    text: str = ""
    url_contains: str = ""
    seconds: float = 1.0
    state: Literal["attached", "detached", "visible", "hidden"] = "visible"
    timeout_ms: int = 15000
    #: -1 = main page; 0..N = entry in browser_snapshot frames
    frame_index: int = -1


class BrowserScreenshotArgs(BaseModel):
    name: str = ""
    full_page: bool = False
    selector: str = ""
    ref: str = ""
    #: -1 = main page; 0..N = entry in browser_snapshot frames
    frame_index: int = -1


class BrowserViewportArgs(BaseModel):
    width: int = 1280
    height: int = 800


class BrowserEvalArgs(BaseModel):
    expression: str
    max_chars: int = 8000
    #: -1 = main page; 0..N = entry in browser_snapshot frames
    frame_index: int = -1


class BrowserTraceArgs(BaseModel):
    name: str = "trace"


class BrowserMetricsArgs(BaseModel):
    pass


class BrowserFileUploadArgs(BaseModel):
    selector: str = ""
    ref: str = ""
    path: str
    #: -1 = main page; 0..N = entry in browser_snapshot frames
    frame_index: int = -1


class BrowserDownloadArgs(BaseModel):
    url: str = ""
    selector: str = ""
    ref: str = ""
    name: str = ""
    timeout_ms: int = 30000


class BrowserPDFArgs(BaseModel):
    name: str = ""
    landscape: bool = False
    print_background: bool = True


class BrowserConsoleArgs(BaseModel):
    max_items: int = 50
    level: str = ""
    contains: str = ""
    clear: bool = False


class BrowserNetworkArgs(BaseModel):
    max_items: int = 50
    contains: str = ""
    failed_only: bool = False
    clear: bool = False


class BrowserDialogArgs(BaseModel):
    action: Literal["status", "accept", "dismiss"] = "status"
    prompt_text: str = ""


class BrowserError(RuntimeError):
    pass


BROWSER_ENGINES = ("chromium", "chrome", "msedge", "firefox", "webkit")
_CHROMIUM_ENGINES = frozenset({"chromium", "chrome", "msedge"})
_ENGINE_CHANNELS = {"chrome": "chrome", "msedge": "msedge"}
_PROFILE_RE = re.compile(r"[A-Za-z0-9._-]{1,64}")
_CHROME_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)


@dataclass(frozen=True)
class BrowserOptions:
    """Per-workdir browser execution surface.

    The options are part of the worker identity: changing one rebuilds the
    worker on the next browser action instead of silently keeping the old
    engine/profile.
    """

    engine: str = "chromium"
    profile: str = ""
    cdp_endpoint: str = ""
    headless: bool = True
    site_rules: tuple[SiteRule, ...] = ()


def browser_options(cfg: Any | None) -> BrowserOptions:
    agent = getattr(cfg, "agent", None) if cfg is not None else None
    engine = str(getattr(agent, "browser_engine", "chromium") or "chromium")
    profile = str(getattr(agent, "browser_profile", "") or "").strip()
    endpoint = str(getattr(agent, "browser_cdp_endpoint", "") or "").strip()
    headless = bool(getattr(agent, "browser_headless", True))
    try:
        rules = tuple(parse_site_rules(list(getattr(agent, "browser_site_rules", []) or [])))
    except ValueError as exc:
        raise BrowserError(f"browser_site_rules 无效: {exc}") from exc
    return BrowserOptions(
        engine=engine,
        profile=profile,
        cdp_endpoint=endpoint,
        headless=headless,
        site_rules=rules,
    )


def _engine_family(engine: str) -> Literal["chromium", "firefox", "webkit"]:
    if engine in _CHROMIUM_ENGINES:
        return "chromium"
    if engine == "firefox":
        return "firefox"
    if engine == "webkit":
        return "webkit"
    raise BrowserError(
        f"不支持的浏览器引擎: {engine!r}（可选 {'/'.join(BROWSER_ENGINES)}）"
    )


def _engine_channel(engine: str) -> str | None:
    return _ENGINE_CHANNELS.get(engine)


def _profile_dir(workdir: Path, profile: str) -> Path | None:
    name = profile.strip()
    if not name:
        return None
    if not _PROFILE_RE.fullmatch(name) or name in {".", ".."}:
        raise BrowserError(
            "browser_profile 只能包含字母、数字、点、下划线与短横线（1-64 字符）"
        )
    return workdir.resolve() / BROWSER_DIR / "profiles" / name



def _is_local_file(url: str, workdir: Path) -> tuple[bool, str]:
    parsed = urlparse(url)
    if parsed.scheme != "file":
        return False, ""
    raw = unquote(parsed.path or "")
    if parsed.netloc and parsed.netloc not in {"", "localhost"}:
        raw = f"//{parsed.netloc}{raw}"
    # Windows file URIs are ``file:///C:/...``. Strip the URI's leading slash
    # before constructing Path; Path('/C:/...') on Windows normalizes to a
    # drive-relative string and escapes the workspace check.
    if raw.startswith("/") and len(raw) > 3 and raw[2] == ":":
        raw = raw[1:]
    path = Path(raw)
    try:
        resolved = path.resolve()
        resolved.relative_to(workdir.resolve())
    except ValueError:
        return True, "file:// 路径必须位于工作目录内"
    if not resolved.exists():
        return True, f"文件不存在: {resolved}"
    return True, ""


def validate_browser_url(url: str, workdir: Path) -> None:
    parsed = urlparse(url)
    if parsed.scheme == "file":
        inside, error = _is_local_file(url, workdir)
        if not inside:
            raise BrowserError("只允许打开工作目录内的 file:// 页面")
        if error:
            raise BrowserError(error)
        return
    if parsed.scheme not in {"http", "https"}:
        raise BrowserError("只允许 http/https 或工作目录内 file:// 页面")
    from spark.tools.web import _assert_fetchable

    try:
        _assert_fetchable(url)
    except ValueError as exc:
        raise BrowserError(str(exc)) from exc


def normalize_navigation_target(target: str) -> str:
    """Turn a sidebar omnibox entry into a URL.

    A bare phrase is searched on Bing.  A host-looking string gets HTTPS, so
    ``bing.com`` and ``github.com/badhope/spark`` both work without a scheme.
    Empty input opens the built-in home page.
    """
    target = (target or "").strip()
    if not target:
        return DEFAULT_BROWSER_HOME
    parsed = urlparse(target)
    if parsed.scheme in {"http", "https", "file"}:
        return target
    if target.startswith("//"):
        return "https:" + target
    host = target.split("/", 1)[0]
    if " " not in target and ("." in host or host.startswith("localhost")):
        return "https://" + target
    return DEFAULT_BROWSER_SEARCH + quote_plus(target) + _SEARCH_SUFFIX


def browser_home() -> str:
    return DEFAULT_BROWSER_HOME


def search_url(query: str) -> str:
    return DEFAULT_BROWSER_SEARCH + quote_plus(query.strip()) + _SEARCH_SUFFIX


def _log_url(url: str) -> str:
    """Keep console/network evidence useful without leaking query secrets."""
    try:
        parsed = urlparse(url)
        if parsed.scheme in {"http", "https"}:
            return f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
    except Exception:
        pass
    return url[:500]

def _page_guid(page: Any) -> str:
    """Stable identity for a Playwright page across event/returned wrappers."""
    try:
        return str(page._impl_obj._guid)
    except Exception:
        return str(id(page))
