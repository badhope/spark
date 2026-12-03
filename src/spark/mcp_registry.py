"""MCP registry 聚合代理（P1-7）。

聚合官方 registry（``registry.modelcontextprotocol.io`` v0）与 Glama 评分，
并对"国内可用性"做启发式判定：需要境外 OAuth / 被墙域名的条目标记并默认过滤。

设计要点：

* 所有外部 HTTP 调用集中在 :func:`search_servers`，可注入 ``httpx.Client``
  （测试用 ``httpx.MockTransport`` 完全离线）。
* 网络不可达时**优雅降级**：返回内置离线数据集，``source == "offline"``，
  并把原始错误放进 ``error`` 字段，前端 UI 照常渲染。
* :func:`assess_china_availability` 是纯函数规则集，可扩展：新增规则只需往
  常量集合里加条目，单测随之覆盖。
* Glama 公开 API 需要 API key（401 即降级为 ``None``）；另提供
  :func:`parse_glama_search_html` 作为公开页面抓取的兜底解析器（当前页面无
  评分字段时返回 ``None``，结构与单测已就位）。
"""

from __future__ import annotations

import copy
import logging
import os
import re
from typing import Any
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

REGISTRY_SEARCH_URL = "https://registry.modelcontextprotocol.io/v0/servers"
GLAMA_API_URL = "https://glama.ai/api/mcp/v1/servers"
GLAMA_SEARCH_URL = "https://glama.ai/mcp/servers"

# 实测该 search 接口在沙箱代理下冷启动可达 25s+，超时给 30s 余量。
DEFAULT_TIMEOUT = 30.0
DEFAULT_LIMIT = 20
MAX_LIMIT = 50

# ---------------------------------------------------------------------------
# 国内可用性规则（可扩展）
# ---------------------------------------------------------------------------

# 境外 OAuth 授权域名（host 后缀匹配）——这类 remote 在国内即使能连通，登录
# 链路也会被墙，直接判不可用。
OVERSEAS_OAUTH_HOSTS: frozenset[str] = frozenset(
    {
        "accounts.google.com",
        "oauth2.googleapis.com",
        "login.microsoftonline.com",
        "github.com",  # github.com/login/oauth/*
        "api.dropboxapi.com",
        "login.okta.com",
        "auth0.com",
        "keycloak",
        "auth.myunited.com",
    }
)

# 国内已知不可达的域名后缀。保守列表，只放"稳定被墙"的；误判宁可放过。
BLOCKED_HOST_SUFFIXES_CN: tuple[str, ...] = (
    "googleapis.com",
    "google.com",
    "google.dev",
    "gstatic.com",
    "googleusercontent.com",
    "githubusercontent.com",
)

# 需要境外凭证的环境变量前缀 —— 可运行但对国内用户有门槛，标 risk。
OVERSEAS_CRED_ENV_PREFIXES: tuple[str, ...] = (
    "GCS_",
    "GOOGLE_",
    "AWS_",
    "AZURE_",
    "GCP_",
)


def _host(url: str) -> str:
    try:
        return (urlparse(url).hostname or "").lower()
    except ValueError:
        return ""


def assess_china_availability(entry: dict[str, Any]) -> dict[str, Any]:
    """纯函数：根据解析后的 entry 判定国内可用性。

    返回 ``{"verdict": "available" | "risk" | "unreachable", "reasons": [str, ...]}``。
    """

    reasons: list[str] = []
    verdict = "available"

    # 1) remote URL：境外 OAuth / 被墙域名 → 不可用
    for remote in entry.get("remotes") or []:
        url = remote.get("url") or ""
        host = _host(url)
        if not host:
            continue
        if any(host == h or host.endswith("." + h) for h in OVERSEAS_OAUTH_HOSTS):
            reasons.append("requires_overseas_oauth")
            verdict = "unreachable"
            break
        if any(host.endswith(suf) for suf in BLOCKED_HOST_SUFFIXES_CN):
            reasons.append(f"blocked_domain:{host}")
            verdict = "unreachable"
            break

    # 2) 必填环境变量：境外云凭证 → risk
    for env in entry.get("required_env") or []:
        name = str(env.get("name") or "").upper()
        if name.startswith(OVERSEAS_CRED_ENV_PREFIXES):
            reasons.append(f"requires_overseas_cred:{env.get('name')}")
            if verdict != "unreachable":
                verdict = "risk"

    if not reasons:
        reasons.append("ok")
    return {"verdict": verdict, "reasons": reasons}


# ---------------------------------------------------------------------------
# 内置精选（CP-02）
# ---------------------------------------------------------------------------
#
# 旧 0.x 设置页把这份列表硬编码在 SettingsModal 里；1.0.1 删除隐藏页时一起
# 丢了，1.4.0 只恢复了 Registry 搜索。这里把它放回后端，理由有三：
#   * 离线/弱网也能一键加入，不依赖 registry.modelcontextprotocol.io；
#   * 测试可以直接断言“精选恰好 10 个”和每个条目的命令/白名单；
#   * 前端不再维护第二份数据，不会和 MCP 配置解析漂移。
#
# 这些条目只填写表单，不自动拉起进程（npx/uvx 首次下载由用户保存后触发）。


def _preset(
    name: str,
    title: str,
    title_en: str,
    description: str,
    description_en: str,
    *,
    command: str,
    args: list[str],
    readonly_tools: list[str],
    allowed_tools: list[str],
    repository_url: str = "",
    reasons: list[str] | None = None,
) -> dict[str, Any]:
    item: dict[str, Any] = {
        "name": name,
        "title": title,
        "title_en": title_en,
        "description": description,
        "description_en": description_en,
        "version": "builtin",
        "repository_url": repository_url,
        "transport": "stdio",
        "remotes": [],
        "remote_url": None,
        "suggested_command": command,
        "suggested_args": args,
        "suggested_readonly_tools": readonly_tools,
        "suggested_allowed_tools": allowed_tools,
        "required_env": [],
        "glama": None,
        "builtin": True,
    }
    item["china"] = assess_china_availability(item)
    if reasons:
        item["china"]["reasons"] = reasons
    return item


BUILTIN_MCP_PRESETS: tuple[dict[str, Any], ...] = (
    _preset(
        "playwright",
        "Playwright 浏览器",
        "Playwright browser",
        "多引擎浏览器自动化：导航、快照、点击、输入、截图、控制台与网络。",
        "Multi-engine browser automation: navigate, snapshot, click, type, screenshot, console and network.",
        command="npx",
        args=["-y", "@playwright/mcp@latest"],
        readonly_tools=[
            "browser_snapshot",
            "browser_take_screenshot",
            "browser_console_messages",
            "browser_network_requests",
        ],
        allowed_tools=[
            "browser_navigate",
            "browser_navigate_back",
            "browser_navigate_forward",
            "browser_snapshot",
            "browser_click",
            "browser_type",
            "browser_press_key",
            "browser_hover",
            "browser_select_option",
            "browser_wait_for",
            "browser_tabs",
            "browser_take_screenshot",
            "browser_console_messages",
            "browser_network_requests",
            "browser_file_upload",
            "browser_handle_dialog",
            "browser_close",
        ],
        repository_url="https://github.com/microsoft/playwright-mcp",
        reasons=["npm package; browser binaries may need a one-time download"],
    ),
    _preset(
        "playwright-extension",
        "Playwright 扩展桥",
        "Playwright extension bridge",
        "复用已登录的 Chrome / Edge 标签页：扩展模式接管当前窗口，不另起隔离浏览器。",
        "Reuse logged-in Chrome / Edge tabs through extension mode instead of launching an isolated browser.",
        command="npx",
        args=["-y", "@playwright/mcp@latest", "--extension"],
        readonly_tools=[
            "browser_snapshot",
            "browser_take_screenshot",
            "browser_console_messages",
            "browser_network_requests",
        ],
        allowed_tools=[
            "browser_snapshot",
            "browser_take_screenshot",
            "browser_console_messages",
            "browser_network_requests",
        ],
        repository_url="https://github.com/microsoft/playwright-mcp",
        reasons=["npm package; install the Playwright MCP Bridge extension once"],
    ),
    _preset(
        "chrome-devtools",
        "Chrome DevTools",
        "Chrome DevTools",
        "Chrome/Chromium 深度调试：网络、控制台、性能 trace、CSS 检查与页面自动化。",
        "Deep Chrome/Chromium debugging: network, console, performance traces, CSS inspection and page automation.",
        command="npx",
        args=["-y", "chrome-devtools-mcp@latest"],
        readonly_tools=[
            "take_snapshot",
            "take_screenshot",
            "list_console_messages",
            "list_network_requests",
            "get_css_styles",
        ],
        allowed_tools=[
            "navigate_page",
            "new_page",
            "close_page",
            "select_page",
            "list_pages",
            "take_snapshot",
            "take_screenshot",
            "click",
            "fill",
            "fill_form",
            "hover",
            "press_key",
            "drag",
            "upload_file",
            "list_console_messages",
            "get_console_message",
            "list_network_requests",
            "get_network_request",
            "performance_start_trace",
            "performance_stop_trace",
            "performance_analyze_insight",
            "evaluate_script",
            "get_css_styles",
        ],
        repository_url="https://github.com/ChromeDevTools/chrome-devtools-mcp",
        reasons=["npm package; Chrome must be installed"],
    ),
    _preset(
        "git",
        "Git 本地仓库",
        "Git local repository",
        "本地 Git 只读查询：status / diff / log / show / branch。",
        "Read-only local Git: status / diff / log / show / branch.",
        command="uvx",
        args=["mcp-server-git", "--repository", "."],
        readonly_tools=[
            "git_status",
            "git_diff",
            "git_diff_staged",
            "git_diff_unstaged",
            "git_log",
            "git_show",
            "git_branch",
        ],
        allowed_tools=[
            "git_status",
            "git_diff",
            "git_diff_staged",
            "git_diff_unstaged",
            "git_log",
            "git_show",
            "git_branch",
        ],
        reasons=["local stdio; no API key required"],
    ),
    _preset(
        "sequential-thinking",
        "Sequential Thinking",
        "Sequential Thinking",
        "把复杂问题拆成可回退的思考步骤。",
        "Break complex problems into reversible reasoning steps.",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-sequential-thinking"],
        readonly_tools=["*"],
        allowed_tools=["*"],
        reasons=["local stdio; no API key required"],
    ),
    _preset(
        "memory",
        "Memory 知识图谱",
        "Memory knowledge graph",
        "本地持久化实体与关系，跨会话积累项目知识。",
        "Persist entities and relations locally across sessions.",
        command="npx",
        args=["-y", "@modelcontextprotocol/server-memory"],
        readonly_tools=["read_graph", "search_nodes", "open_nodes"],
        allowed_tools=["read_graph", "search_nodes", "open_nodes"],
        reasons=["local stdio; no API key required"],
    ),
    _preset(
        "repomix",
        "Repomix 仓库打包",
        "Repomix repository pack",
        "把本地或远程仓库压成 AI 友好文件，支持 Tree-sitter 压缩、搜索与沙箱模式。",
        "Pack local or remote repositories into AI-friendly files with Tree-sitter compression, search and sandbox mode.",
        command="npx",
        args=["-y", "repomix", "--mcp", "--sandbox"],
        readonly_tools=[
            "pack_codebase",
            "read_repomix_output",
            "grep_repomix_output",
            "file_system_read_file",
            "file_system_read_directory",
        ],
        allowed_tools=[
            "pack_codebase",
            "read_repomix_output",
            "grep_repomix_output",
            "file_system_read_file",
            "file_system_read_directory",
        ],
        repository_url="https://github.com/yamadashy/repomix",
        reasons=["npm package; sandbox mode is local-only and root-confined"],
    ),
    _preset(
        "markitdown",
        "MarkItDown 文档转换",
        "MarkItDown document converter",
        "把 PDF、Word、PPT、Excel、图片等转成 Markdown，供知识库与上下文使用。",
        "Convert PDF, Word, PPT, Excel and images to Markdown for knowledge and context.",
        command="uvx",
        args=["markitdown-mcp"],
        readonly_tools=[],
        allowed_tools=["convert_to_markdown"],
        repository_url="https://github.com/microsoft/markitdown",
        reasons=["PyPI package; local stdio; no API key required"],
    ),
    _preset(
        "time",
        "Time 时间换算",
        "Time and timezone",
        "查询当前时间与跨时区换算，不访问网络。",
        "Current time and timezone conversion without network access.",
        command="uvx",
        args=["mcp-server-time"],
        readonly_tools=["get_current_time", "convert_time"],
        allowed_tools=["get_current_time", "convert_time"],
        reasons=["PyPI package; local stdio; no API key required"],
    ),
    _preset(
        "fetch",
        "Fetch 网页抓取",
        "Fetch web content",
        "抓取网页并转成 Markdown，适合给模型补充公开资料；仍受宿主机网络策略约束。",
        "Fetch web pages as Markdown for public references; still subject to host network policy.",
        command="uvx",
        args=["mcp-server-fetch"],
        readonly_tools=["fetch"],
        allowed_tools=["fetch"],
        reasons=["PyPI package; local stdio; outbound requests follow host network policy"],
    ),
    # CP-03：Serena 作为“深度代码智能”可选项，不替换 Spark 自有 LSP。
    # 首次启动会从 GitHub 拉源码并建环境，故不默认启用，只进入精选表单。
    _preset(
        "serena",
        "Serena 代码智能",
        "Serena code intelligence",
        "符号级查找、引用、类型层级与安全重构；需要 uv 与 Git，首次启动会下载 Serena 源码。",
        "Symbol-level lookup, references, type hierarchy and safe refactoring; requires uv and Git, first run downloads Serena.",
        command="uvx",
        args=[
            # --native-tls：uvx 自带的 rustls 在部分企业/代理 CA 下会报
            # UnknownIssuer；不让首次安装直接死在这里。
            "--native-tls",
            "--from",
            "git+https://github.com/oraios/serena",
            "serena",
            "start-mcp-server",
            "--context",
            "claude-code",
            # 新版 Serena 默认 REPL 接口只暴露 serena_repl，白名单里的
            # find_symbol / find_referencing_symbols 会全部落空；显式用 tools。
            "--agent-interface",
            "tools",
            "--project",
            ".",
        ],
        # 只读工具按 `--context claude-code --agent-interface tools` 的真实
        # 暴露面列；旧版 ide-assistant 的 read_file/list_dir/search_for_pattern
        # 在该上下文已被排除，不能再写进白名单冒充可用。
        readonly_tools=[
            "find_symbol",
            "find_referencing_symbols",
            "find_declaration",
            "find_implementations",
            "get_symbols_overview",
            "get_diagnostics_for_file",
            "read_memory",
            "list_memories",
            "initial_instructions",
        ],
        allowed_tools=[
            "find_symbol",
            "find_referencing_symbols",
            "find_declaration",
            "find_implementations",
            "get_symbols_overview",
            "get_diagnostics_for_file",
            "read_memory",
            "list_memories",
            "initial_instructions",
            "replace_symbol_body",
            "insert_after_symbol",
            "insert_before_symbol",
            "rename_symbol",
            "safe_delete_symbol",
            "replace_content",
            "replace_in_files",
            "write_memory",
            "edit_memory",
            "delete_memory",
            "rename_memory",
        ],
        repository_url="https://github.com/oraios/serena",
        reasons=["uvx from Git; first run downloads the repo; LSP fallback stays built in"],
    ),
)


def builtin_presets(
    query: str = "", *, include_unavailable: bool = False
) -> list[dict[str, Any]]:
    """返回内置精选的深拷贝；空查询给全部，非空按名称/标题/描述匹配。"""

    items = [copy.deepcopy(item) for item in BUILTIN_MCP_PRESETS]
    q = (query or "").strip().lower()
    if q:
        items = [
            item
            for item in items
            if q in item["name"].lower()
            or q in item["title"].lower()
            or q in (item.get("title_en") or "").lower()
            or q in item["description"].lower()
            or q in (item.get("description_en") or "").lower()
        ]
    if not include_unavailable:
        items = [item for item in items if item["china"]["verdict"] != "unreachable"]
    return items


# ---------------------------------------------------------------------------
# Registry 响应解析（纯函数）
# ---------------------------------------------------------------------------


def _pick_latest_version(entries: list[dict[str, Any]]) -> dict[str, Any]:
    """同一 server 会返回多个版本，优先取 isLatest。"""

    for e in entries:
        meta = (e.get("_meta") or {}).get("io.modelcontextprotocol.registry/official") or {}
        if meta.get("isLatest"):
            return e
    return entries[0]


def _suggested_command(pkg: dict[str, Any]) -> tuple[str, list[str]]:
    """从 package 描述构造 stdio 启动命令。

    registry 里 runtimeHint 常见值：``npx`` / ``uvx`` / ``docker``；
    部分条目省略 runtimeHint 但 transport=stdio + npm identifier，按约定补 npx。
    """

    runtime = (pkg.get("runtimeHint") or "").strip()
    transport = (pkg.get("transport") or {}).get("type") or ""
    args = [
        str(a.get("value")) for a in pkg.get("runtimeArguments") or [] if a.get("value") is not None
    ]
    identifier = (pkg.get("identifier") or "").strip()
    registry_type = (pkg.get("registryType") or "").strip().lower()
    if not runtime:
        if transport == "stdio" and registry_type == "npm" and identifier:
            runtime = "npx"
            if "-y" not in args:
                args = ["-y", *args]
        else:
            return "", []
    if runtime in {"npx", "uvx"} and identifier and identifier not in args:
        args.append(identifier)
    return runtime, args


def _registry_remotes(remotes: list[dict[str, Any]]) -> list[dict[str, str]]:
    return [
        {"url": r.get("url") or "", "type": r.get("type") or ""} for r in remotes
    ]


def _registry_required_env(pkg: dict[str, Any]) -> list[dict[str, Any]]:
    return [
        {
            "name": e.get("name") or "",
            "required": bool(e.get("isRequired")),
            "secret": bool(e.get("isSecret")),
        }
        for e in pkg.get("environmentVariables") or []
    ]


def _registry_entry(name: str, versions: list[dict[str, Any]]) -> dict[str, Any]:
    item = _pick_latest_version(versions)
    srv = item.get("server") or {}
    pkgs = srv.get("packages") or []
    pkg = next(
        (p for p in pkgs if (p.get("transport") or {}).get("type") == "stdio"),
        pkgs[0] if pkgs else {},
    )
    command, args = _suggested_command(pkg)
    remotes = srv.get("remotes") or []
    transport = "stdio" if pkg else ("remote" if remotes else "unknown")
    repo = srv.get("repository") or {}
    return {
        "name": name,
        "title": srv.get("title") or name,
        "description": srv.get("description") or "",
        "version": srv.get("version") or "",
        "repository_url": repo.get("url") or "",
        "transport": transport,
        "remotes": _registry_remotes(remotes),
        "remote_url": remotes[0].get("url") if remotes else None,
        "suggested_command": command or None,
        "suggested_args": args,
        "required_env": _registry_required_env(pkg),
    }

def parse_registry_servers(payload: dict[str, Any]) -> list[dict[str, Any]]:
    """把 registry v0 响应拍平成聚合代理内部的 entry 列表。"""

    by_name: dict[str, list[dict[str, Any]]] = {}
    for item in payload.get("servers") or []:
        srv = item.get("server") or {}
        name = srv.get("name") or ""
        if name:
            by_name.setdefault(name, []).append(item)
    return [_registry_entry(name, versions) for name, versions in by_name.items()]

# ---------------------------------------------------------------------------
# Glama 评分（best-effort）
# ---------------------------------------------------------------------------


def parse_glama_search_html(html: str) -> float | None:
    """从 Glama 公开搜索页 HTML 里 best-effort 抽评分。

    当前 Glama 页面 JSON-LD 不含 aggregateRating，解析器找不到就返回 None；
    结构留好，单测用 mock HTML 覆盖。
    """

    m = re.search(r'"ratingValue"\s*:\s*([0-9]+(?:\.[0-9]+)?)', html)
    if m:
        try:
            return float(m.group(1))
        except ValueError:
            return None
    return None


def _glama_slug(registry_name: str) -> str:
    """registry 名 → Glama slug 的 best-effort 映射。"""

    last = registry_name.rsplit("/", 1)[-1]
    return re.sub(r"[^a-zA-Z0-9_-]", "-", last)


def fetch_glama_rating(registry_name: str, client: httpx.Client) -> dict[str, Any] | None:
    """best-effort 拉 Glama 评分；无 key / 401 / 网络错都返回 None，不抛。"""

    api_key = os.environ.get("GLAMA_API_KEY", "").strip()
    if not api_key:
        return None
    try:
        resp = client.get(
            f"{GLAMA_API_URL}/{_glama_slug(registry_name)}",
            headers={"Authorization": f"Bearer {api_key}"},
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        rating = data.get("rating") or data.get("score")
        if rating is None:
            return None
        return {
            "score": float(rating),
            "count": int(data.get("ratingCount") or data.get("reviewCount") or 0),
            "source": "api",
        }
    except (httpx.HTTPError, ValueError) as exc:
        logger.debug("glama rating fetch failed for %s: %s", registry_name, exc)
        return None


# ---------------------------------------------------------------------------
# 离线数据集（降级 + 测试）
# ---------------------------------------------------------------------------


def _offline_dataset() -> list[dict[str, Any]]:
    """内置离线样本：覆盖 available / risk / unreachable 三种判定。"""

    return [
        {
            "name": "offline/filesystem",
            "title": "Filesystem (离线样本)",
            "description": "本地文件读写 MCP server（npm 包，国内可用 npmmirror）。",
            "version": "0.1.0",
            "repository_url": "https://github.com/modelcontextprotocol/servers",
            "transport": "stdio",
            "remotes": [],
            "remote_url": None,
            "suggested_command": "npx",
            "suggested_args": ["-y", "@modelcontextprotocol/server-filesystem"],
            "required_env": [],
        },
        {
            "name": "offline/gcs-bucket",
            "title": "GCS Bucket (离线样本)",
            "description": "Google Cloud Storage 桥接 —— 需要境外云凭证，标 risk。",
            "version": "0.1.5",
            "repository_url": "https://github.com/pulsemcp/mcp-servers",
            "transport": "stdio",
            "remotes": [],
            "remote_url": None,
            "suggested_command": "npx",
            "suggested_args": ["-y", "remote-filesystem-mcp-server"],
            "required_env": [
                {"name": "GCS_BUCKET", "required": True, "secret": False},
                {"name": "GCS_PRIVATE_KEY", "required": False, "secret": True},
            ],
        },
        {
            "name": "offline/remote-oauth",
            "title": "Remote OAuth (离线样本)",
            "description": "streamable-http remote，登录走 accounts.google.com —— 判不可用。",
            "version": "1.0.0",
            "repository_url": "",
            "transport": "remote",
            "remotes": [{"url": "https://accounts.google.com/mcp", "type": "streamable-http"}],
            "remote_url": "https://accounts.google.com/mcp",
            "suggested_command": None,
            "suggested_args": [],
            "required_env": [],
        },
        {
            "name": "offline/remote-blocked",
            "title": "Blocked Host (离线样本)",
            "description": "remote 域名落在被墙列表，判不可用。",
            "version": "1.0.0",
            "repository_url": "",
            "transport": "remote",
            "remotes": [{"url": "https://api.googleapis.com/mcp", "type": "streamable-http"}],
            "remote_url": "https://api.googleapis.com/mcp",
            "suggested_command": None,
            "suggested_args": [],
            "required_env": [],
        },
    ]


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------


def _build_client(timeout: float) -> httpx.Client:
    return httpx.Client(timeout=timeout, follow_redirects=True)


def _attach_china_verdict(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    for it in items:
        it["china"] = assess_china_availability(it)
    return items


def search_servers(
    query: str,
    limit: int = DEFAULT_LIMIT,
    *,
    client: httpx.Client | None = None,
    include_unavailable: bool = False,
    offline_fallback: bool = True,
    timeout: float = DEFAULT_TIMEOUT,
) -> dict[str, Any]:
    """聚合搜索入口。

    返回::

        {
          "items": [...],
          "source": "live" | "offline",
          "error": str | None,
          "filtered_out": int,
        }
    """

    query = (query or "").strip()
    limit = max(1, min(int(limit or DEFAULT_LIMIT), MAX_LIMIT))
    curated = builtin_presets(query, include_unavailable=include_unavailable)
    # 空查询不访问外网：首屏直接给内置精选，避免 registry 冷启动 25s+ 把设置页
    # 卡成空白。用户输入关键词后再走 live registry，并把匹配的精选置顶。
    if not query:
        return {
            "items": curated,
            "source": "builtin",
            "error": None,
            "filtered_out": 0,
        }
    owns_client = client is None
    client = client or _build_client(timeout)

    try:
        try:
            resp = client.get(
                REGISTRY_SEARCH_URL,
                params={"search": query, "version": "latest", "limit": limit},
            )
            resp.raise_for_status()
            payload = resp.json()
            items = _attach_china_verdict(parse_registry_servers(payload))
            source = "live"
            error = None
        except (httpx.HTTPError, ValueError) as exc:
            if not offline_fallback:
                return {
                    "items": curated,
                    "source": "offline",
                    "error": str(exc),
                    "filtered_out": 0,
                }
            logger.info("registry unreachable (%s), falling back to offline dataset", exc)
            items = _attach_china_verdict(_offline_dataset())
            if query:
                ql = query.lower()
                items = [
                    it
                    for it in items
                    if ql in it["name"].lower()
                    or ql in it["title"].lower()
                    or ql in it["description"].lower()
                ]
            source = "offline"
            error = f"registry 不可达，已切换到离线样本：{exc}"

        # Glama 评分 best-effort（仅 live 且配置了 GLAMA_API_KEY 时打 API）
        for it in items:
            if source == "live" and os.environ.get("GLAMA_API_KEY"):
                it["glama"] = fetch_glama_rating(it["name"], client)
            else:
                it.setdefault("glama", None)

        filtered_out = 0
        if not include_unavailable:
            kept = []
            for it in items:
                if it["china"]["verdict"] == "unreachable":
                    filtered_out += 1
                else:
                    kept.append(it)
            items = kept

        # 精选不受 registry 网络影响，始终排在搜索结果前面。
        items = curated + items
        return {"items": items, "source": source, "error": error, "filtered_out": filtered_out}
    finally:
        if owns_client:
            client.close()
