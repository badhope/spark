import socket
from pathlib import Path

import pytest

from spark.config import SparkConfig
from spark.sandbox import WorkdirSandbox
from spark.tools import search, web


@pytest.fixture()
def sandbox(tmp_path: Path) -> WorkdirSandbox:
    (tmp_path / "src").mkdir()
    (tmp_path / "node_modules").mkdir()
    (tmp_path / "src" / "app.py").write_text("def main():\n    print('hello needle')\n")
    (tmp_path / "src" / "util.ts").write_text("export const needle = 1;\n")
    (tmp_path / "node_modules" / "lib.js").write_text("needle inside deps\n")
    (tmp_path / "README.md").write_text("# project\n")
    return WorkdirSandbox(tmp_path)


def test_grep_finds_matches_with_skip(sandbox: WorkdirSandbox) -> None:
    result = search.grep_tool(sandbox, search.GrepArgs(pattern="needle"))
    assert result.ok
    results = result.payload["results"]
    assert any("src/app.py" in r for r in results)
    assert any("src/util.ts" in r for r in results)
    assert not any("node_modules" in r for r in results)


def test_glob_and_grep_skip_protected_paths(tmp_path: Path) -> None:
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "config").write_text("remote=secret")
    (tmp_path / ".spark").mkdir()
    (tmp_path / ".spark" / "settings.yaml").write_text("token=secret")
    (tmp_path / ".env").write_text("API_KEY=secret")
    (tmp_path / "visible.txt").write_text("ok")

    cfg = SparkConfig()
    cfg.agent.protected_paths = [".git", ".spark", ".env"]
    box = WorkdirSandbox(tmp_path, cfg)

    globbed = search.glob_tool(box, search.GlobArgs(pattern="**/*"))
    assert globbed.ok
    assert globbed.payload["files"] == ["visible.txt"]

    grepped = search.grep_tool(box, search.GrepArgs(pattern="secret", path="."))
    assert grepped.ok
    assert grepped.payload["results"] == []


def test_grep_glob_filter(sandbox: WorkdirSandbox) -> None:
    result = search.grep_tool(sandbox, search.GrepArgs(pattern="needle", glob="*.py"))
    results = result.payload["results"]
    assert all(r.startswith("src/app.py") for r in results)


def test_grep_single_file_path(sandbox: WorkdirSandbox) -> None:
    result = search.grep_tool(
        sandbox, search.GrepArgs(pattern="needle", path="src/app.py")
    )
    assert result.ok
    assert result.payload["count"] == 1
    assert result.payload["results"] == ["src/app.py:2: print('hello needle')"]


def test_grep_invalid_regex(sandbox: WorkdirSandbox) -> None:
    result = search.grep_tool(sandbox, search.GrepArgs(pattern="([unclosed"))
    assert not result.ok
    assert "invalid regex" in result.payload["error"]


def test_glob_pattern(sandbox: WorkdirSandbox) -> None:
    result = search.glob_tool(sandbox, search.GlobArgs(pattern="src/**/*.ts"))
    assert result.ok
    assert result.payload["files"] == ["src/util.ts"]


def test_glob_no_match(sandbox: WorkdirSandbox) -> None:
    result = search.glob_tool(sandbox, search.GlobArgs(pattern="**/*.rs"))
    assert result.ok
    assert result.payload["count"] == 0


def test_grep_escape_outside_workdir(sandbox: WorkdirSandbox) -> None:
    result = search.grep_tool(sandbox, search.GrepArgs(pattern="x", path="../.."))
    assert not result.ok


def test_grep_respects_gitignore(sandbox: WorkdirSandbox) -> None:
    root = sandbox.root
    (root / ".gitignore").write_text("ignored/\n*.log\n", encoding="utf-8")
    (root / "ignored").mkdir()
    (root / "ignored" / "hidden.py").write_text("needle\n", encoding="utf-8")
    (root / "debug.log").write_text("needle\n", encoding="utf-8")
    result = search.grep_tool(sandbox, search.GrepArgs(pattern="needle"))
    assert result.ok
    assert not any("ignored/" in item or "debug.log" in item for item in result.payload["results"])


def test_fetch_page_parses_html() -> None:
    html = "<html><head><title>T</title></head><body><script>bad()</script><p>hello world</p><p>second</p></body></html>"
    import httpx

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, html=html, headers={"content-type": "text/html"})

    import httpx._transports.mock

    original = httpx.Client
    # DNS 也要密封：fake-IP 代理环境（198.18.0.0/15）下 getaddrinfo 会把
    # 任何域名解析到非公网地址，被 SSRF 防护拒绝——HTTP 已 mock，这里
    # 把解析结果也固定为公网地址，测试不再依赖真实 DNS。
    original_getaddrinfo = socket.getaddrinfo
    fake_getaddrinfo = lambda host, *a, **kw: [  # noqa: E731
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443))
    ]
    try:
        httpx.Client = lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs)
        socket.getaddrinfo = fake_getaddrinfo
        page = web.fetch_page("https://example.com/x", 5000)
    finally:
        httpx.Client = original
        socket.getaddrinfo = original_getaddrinfo
    assert page["title"] == "T"
    assert "hello world" in page["content"]
    assert "bad()" not in page["content"]


def test_fetch_rejects_non_http() -> None:
    with pytest.raises(ValueError):
        web.fetch_page("file:///etc/passwd", 1000)


def test_search_web_prefers_bing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        web,
        "bing_search",
        lambda query, max_results: [
            {"title": "bing", "url": "https://bing.example", "snippet": "s"}
        ],
    )

    def _boom(query, max_results):
        raise AssertionError("ddgs must not be called when Bing returns results")

    monkeypatch.setattr(web, "ddgs_search", _boom)
    results = web.search_web("q", 1)
    assert results[0]["title"] == "bing"


def test_search_web_falls_back_to_ddgs(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(web, "bing_search", lambda query, max_results: [])
    monkeypatch.setattr(
        web,
        "ddgs_search",
        lambda query, max_results: [
            {"title": "ddgs", "url": "https://ddgs.example", "snippet": "s"}
        ],
    )
    results = web.search_web("q", 1)
    assert results[0]["title"] == "ddgs"


def test_registry_schemas_include_new_tools() -> None:
    from spark.tools.registry import ToolContext, ToolRegistry

    cfg = SparkConfig()
    registry = ToolRegistry(ToolContext(sandbox=WorkdirSandbox(Path(".")), config=cfg))
    names = {s["function"]["name"] for s in registry.schemas()}
    assert {"grep", "glob", "web_search", "web_fetch", "update_plan"} <= names
