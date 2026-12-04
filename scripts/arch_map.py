#!/usr/bin/env python3
"""Generate docs/ARCHITECTURE_MAP.md from the runtime import graph."""

from __future__ import annotations

import argparse
import ast
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"
OUT = ROOT / "docs" / "ARCHITECTURE_MAP.md"
HEADER = "# Spark 架构图\n\n> 由 `scripts/arch_map.py` 生成，勿手改。\n\n"


def _module_name(path: Path) -> str:
    rel = path.relative_to(SRC).with_suffix("")
    parts = list(rel.parts)[1:]
    if parts and parts[-1] == "__init__":
        parts.pop()
    return ".".join(["spark", *parts]) if parts else "spark"


class _Imports(ast.NodeVisitor):
    def __init__(self, module: str) -> None:
        self.module = module
        self.package = module.rsplit(".", 1)[0] if not module.endswith(".__init__") else module
        self.names: set[str] = set()

    def visit_If(self, node: ast.If) -> None:
        test = node.test
        if isinstance(test, ast.Name) and test.id == "TYPE_CHECKING":
            return
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        for alias in node.names:
            if alias.name.startswith("spark."):
                self.names.add(alias.name)

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        if node.level:
            base = self.package.split(".")
            up = node.level - 1
            if up:
                base = base[:-up]
            extra = node.module.split(".") if node.module else []
            name = ".".join([*base, *extra])
        else:
            name = node.module or ""
        if name.startswith("spark."):
            self.names.add(name)


def _scan() -> tuple[dict[str, set[str]], dict[str, str]]:
    modules: dict[str, set[str]] = {}
    paths: dict[str, str] = {}
    for path in sorted((SRC / "spark").rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        module = _module_name(path)
        visitor = _Imports(module)
        visitor.visit(ast.parse(path.read_text(encoding="utf-8")))
        modules[module] = {name for name in visitor.names if name != module}
        paths[module] = str(path.relative_to(SRC))
    return modules, paths


def _context(module: str) -> str:
    return module.split(".")[1] if module.startswith("spark.") else "root"


def render() -> str:
    modules, _paths = _scan()
    counts = Counter(_context(module) for module in modules)
    edges = Counter(
        (_context(module), _context(dep))
        for module, deps in modules.items()
        for dep in deps
        if dep in modules and _context(module) != _context(dep)
    )
    lines = [HEADER.rstrip(), "", "## 上下文", "", "| 上下文 | 模块数 |", "|---|---:|"]
    for name, count in sorted(counts.items()):
        lines.append(f"| `{name}` | {count} |")
    lines += ["", "## 依赖边", "", "```mermaid", "graph LR"]
    for name in sorted(counts):
        lines.append(f"  n_{name}[\"{name}\"]")
    for (source, target), count in sorted(edges.items()):
        lines.append(f"  n_{source} -->|{count}| n_{target}")
    lines += ["```", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true", help="fail if the checked-in map is stale")
    args = parser.parse_args()
    content = render()
    if args.check:
        if not OUT.exists() or OUT.read_text(encoding="utf-8") != content:
            print(f"{OUT.relative_to(ROOT)} is stale; run python scripts/arch_map.py", file=sys.stderr)
            return 1
        print(f"{OUT.relative_to(ROOT)} OK")
        return 0
    OUT.write_text(content, encoding="utf-8")
    print(f"wrote {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
