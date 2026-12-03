"""代码智能体检（CP-03 v1.1）。

CP-03 暴露出的真实问题不是“工具没注册”，而是外部依赖失败时只回一句
“language server manager is not initialized”。本模块把 ast-grep、Serena
所需的 uv/git、Repomix 和项目语言服务器拆成可读的检查项，给用户可执行的
修复提示；不把“工具已暴露”冒充“语言服务器已可用”。
"""

from __future__ import annotations

import shutil
from dataclasses import asdict, dataclass
from pathlib import Path

SERVER_FOR_LANGUAGE: dict[str, tuple[str, tuple[str, ...]]] = {
    "python": ("pyright-langserver", ("pyright-langserver", "pylsp")),
    "typescript": ("typescript-language-server", ("typescript-language-server",)),
    "go": ("gopls", ("gopls",)),
    "rust": ("rust-analyzer", ("rust-analyzer",)),
    "cpp": ("clangd", ("clangd",)),
    "java": ("jdtls", ("jdtls",)),
}

_MANIFESTS: tuple[tuple[str, str], ...] = (
    ("pyproject.toml", "python"),
    ("setup.py", "python"),
    ("setup.cfg", "python"),
    ("requirements.txt", "python"),
    ("tsconfig.json", "typescript"),
    ("package.json", "typescript"),
    ("go.mod", "go"),
    ("Cargo.toml", "rust"),
    ("CMakeLists.txt", "cpp"),
    ("compile_commands.json", "cpp"),
    ("pom.xml", "java"),
    ("build.gradle", "java"),
)


@dataclass(frozen=True)
class IntelCheck:
    name: str
    label: str
    ok: bool
    detail: str
    hint: str = ""
    kind: str = "external"  # external | builtin


def _which(name: str) -> str | None:
    return shutil.which(name)


def detect_languages(workdir: Path) -> list[dict[str, str]]:
    """按项目清单推断需要哪些语言服务器；不猜未出现的语言。"""
    found: dict[str, str] = {}
    for manifest, language in _MANIFESTS:
        if (workdir / manifest).exists() and language not in found:
            found[language] = manifest
    return [
        {
            "language": language,
            "manifest": manifest,
            "server": SERVER_FOR_LANGUAGE[language][0],
        }
        for language, manifest in found.items()
    ]


def _check_ast_grep() -> IntelCheck:
    direct = _which("ast-grep")
    if direct:
        return IntelCheck(
            "ast-grep", "ast-grep 结构化搜索", True, f"已找到 {direct}"
        )
    sg = _which("sg")
    if sg:
        return IntelCheck(
            "ast-grep",
            "ast-grep 结构化搜索",
            False,
            f"只找到 {sg}；Linux 的 sg 可能是 setgroups，Spark 不会直接使用",
            "安装 ast-grep：npm i -g @ast-grep/cli",
        )
    return IntelCheck(
        "ast-grep",
        "ast-grep 结构化搜索",
        False,
        "未安装，`ast_grep` 工具会返回安装提示而不是静默回退 grep",
        "安装 ast-grep：npm i -g @ast-grep/cli",
    )


def _check_serena() -> IntelCheck:
    uvx = _which("uvx")
    git = _which("git")
    missing = [name for name, path in (("uvx", uvx), ("git", git)) if not path]
    if missing:
        return IntelCheck(
            "serena",
            "Serena 代码智能",
            False,
            f"缺少 {', '.join(missing)}；Serena 首次启动会从 GitHub 拉源码",
            "安装 uv（含 uvx）与 git 后再启用 Serena 精选",
        )
    return IntelCheck(
        "serena",
        "Serena 代码智能",
        True,
        "uvx 与 git 已就绪；首次启用会下载 Serena，需要可访问 GitHub/PyPI",
    )


def _check_repomix() -> IntelCheck:
    repomix = _which("repomix")
    if repomix:
        return IntelCheck("repomix", "Repomix 仓库打包", True, f"已找到 {repomix}")
    npx = _which("npx")
    if npx:
        return IntelCheck(
            "repomix",
            "Repomix 仓库打包",
            True,
            "未全局安装 repomix，但有 npx；精选首次运行会临时下载",
            kind="external",
        )
    return IntelCheck(
        "repomix",
        "Repomix 仓库打包",
        False,
        "未找到 repomix 或 npx",
        "安装 Node.js（含 npx），或 npm i -g repomix",
    )


def _check_lsp(language: str, manifest: str) -> IntelCheck:
    server, alternatives = SERVER_FOR_LANGUAGE[language]
    found = [_which(name) for name in alternatives]
    found = [path for path in found if path]
    if found:
        return IntelCheck(
            f"lsp-{language}",
            f"{language} 语言服务器",
            True,
            f"已找到 {found[0]}（项目清单 {manifest}）；未实际初始化，Serena 仍可能在 initialize 阶段失败",
        )
    return IntelCheck(
        f"lsp-{language}",
        f"{language} 语言服务器",
        False,
        f"项目有 {manifest}，但未找到 {server}；Serena 的符号查询会初始化失败",
        f"安装 {server}，或先用 Spark 原生 find_symbol（tree-sitter，不依赖 LSP）",
    )


def diagnose_code_intel(workdir: Path) -> dict:
    """返回结构化体检；`ok` 只表示外部深度检索至少有一条可用。"""
    workdir = workdir.resolve()
    languages = detect_languages(workdir)
    checks = [
        IntelCheck(
            "native-symbols",
            "Spark 原生符号检索",
            True,
            "find_symbol / repo_context 走 tree-sitter + 文本扫描，不依赖外部 LSP",
            kind="builtin",
        ),
        _check_ast_grep(),
        _check_serena(),
        _check_repomix(),
    ]
    checks.extend(_check_lsp(item["language"], item["manifest"]) for item in languages)
    external = [c for c in checks if c.kind == "external"]
    ok = any(c.ok for c in external)
    advice = [c.hint for c in external if not c.ok and c.hint]
    return {
        "ok": ok,
        "workdir": str(workdir),
        "languages": languages,
        "checks": [asdict(c) for c in checks],
        "advice": advice,
    }
