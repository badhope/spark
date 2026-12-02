#!/usr/bin/env python3
"""生成 Spark 重构基线报告（W0）。

用法：
    PYTHONPATH=src python scripts/baseline_report.py          # 打印
    PYTHONPATH=src python scripts/baseline_report.py --write  # 写入 docs/refactor/BASELINE.md
"""

from __future__ import annotations

import argparse
import ast
import os
import pathlib
import platform
import re
import subprocess
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
SRC = ROOT / "src" / "spark"
OUT = ROOT / "docs" / "refactor" / "BASELINE.md"


def run(cmd: list[str], env: dict[str, str] | None = None) -> str:
    proc = subprocess.run(cmd, capture_output=True, text=True, env=env)
    return (proc.stdout + proc.stderr).strip()


def import_cost(module: str, runs: int = 3) -> float:
    env = dict(os.environ, PYTHONPATH=str(ROOT / "src"))
    best = 999.0
    for _ in range(runs):
        t = time.perf_counter()
        subprocess.run(
            [sys.executable, "-c", f"import {module}"],
            capture_output=True, env=env, check=False,
        )
        best = min(best, time.perf_counter() - t)
    return best


def loc_stats() -> tuple[int, int, list[tuple[int, str]]]:
    files, total, rows = 0, 0, []
    for path in SRC.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        lines = sum(1 for _ in path.open(encoding="utf-8", errors="ignore"))
        files += 1
        total += lines
        rows.append((lines, str(path.relative_to(ROOT))))
    rows.sort(reverse=True)
    return files, total, rows


def _modules() -> dict[str, pathlib.Path]:
    mods: dict[str, pathlib.Path] = {}
    for path in SRC.rglob("*.py"):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(ROOT / "src").with_suffix("")
        name = ".".join(rel.parts).removesuffix(".__init__")
        mods[name] = path
    return mods


def _edges(mods: dict[str, pathlib.Path]) -> dict[str, set[str]]:
    edges: dict[str, set[str]] = {}
    for name, path in mods.items():
        targets: set[str] = set()
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="ignore"))
        except SyntaxError:
            continue
        for node in ast.walk(tree):
            raw = None
            if isinstance(node, ast.ImportFrom) and node.module and node.module.startswith("spark"):
                raw = node.module
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name.startswith("spark"):
                        targets.add(alias.name)
            if raw:
                targets.add(raw)
        resolved = set()
        for target in targets:
            candidate = target
            while candidate and candidate not in mods and "." in candidate:
                candidate = candidate.rsplit(".", 1)[0]
            if candidate in mods and candidate != name:
                resolved.add(candidate)
        if resolved:
            edges[name] = resolved
    return edges


def cycles(edges: dict[str, set[str]]) -> list[list[str]]:
    index: dict[str, int] = {}
    low: dict[str, int] = {}
    stack: list[str] = []
    on_stack: set[str] = set()
    out: list[list[str]] = []
    counter = 0

    def visit(node: str) -> None:
        nonlocal counter
        index[node] = low[node] = counter
        counter += 1
        stack.append(node)
        on_stack.add(node)
        for nxt in edges.get(node, ()):
            if nxt not in index:
                visit(nxt)
                low[node] = min(low[node], low[nxt])
            elif nxt in on_stack:
                low[node] = min(low[node], index[nxt])
        if low[node] == index[node]:
            comp = []
            while True:
                top = stack.pop()
                on_stack.discard(top)
                comp.append(top)
                if top == node:
                    break
            if len(comp) > 1:
                out.append(comp)

    for node in edges:
        if node not in index:
            visit(node)
    return sorted(out, key=len, reverse=True)


def test_count() -> tuple[int, int]:
    start = time.perf_counter()
    out = run([sys.executable, "-m", "pytest", "--collect-only", "-q", "tests/"])
    count = 0
    match = re.search(r"(\d+) tests? collected", out)
    if match:
        count = int(match.group(1))
    return count, int(time.perf_counter() - start)


def dep_count() -> int:
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    block = re.search(r"dependencies\s*=\s*\[(.*?)\]", text, re.S)
    if not block:
        return 0
    return len(re.findall(r"^\s*\"", block.group(1), re.M))


def memory_total() -> str:
    for line in pathlib.Path("/proc/meminfo").read_text().splitlines():
        if line.startswith("MemTotal:"):
            return f"{int(line.split()[1]) // 1024} MB"
    return "未知"


def build_report() -> str:
    files, total, rows = loc_stats()
    mods = _modules()
    edges = _edges(mods)
    comps = cycles(edges)
    tests, test_secs = test_count()

    cross = 0
    for name, targets in edges.items():
        for target in targets:
            a = name.split(".")[1] if "." in name else ""
            b = target.split(".")[1] if "." in target else ""
            if a and b and a != b:
                cross += 1

    lines = [
        "# Spark 重构基线（自动生成）",
        "",
        f"> 生成时间：{time.strftime('%Y-%m-%d %H:%M:%S')}；机器："
        f"{platform.platform()} / {os.cpu_count()} 核 / {memory_total()}",
        "",
        "## 启动成本",
        "",
        "| 指标 | 数值 |",
        "|---|---|",
        f"| `import spark.web`（3 次取最小） | {import_cost('spark.web'):.2f} s |",
        f"| `import spark`（3 次取最小） | {import_cost('spark'):.2f} s |",
        "",
        "## 规模",
        "",
        "| 指标 | 数值 |",
        "|---|---|",
        f"| Python 文件 | {files} |",
        f"| Python 行数 | {total:,} |",
        f"| 运行时依赖 | {dep_count()} |",
        f"| 测试用例（collect） | {tests} |",
        f"| 测试收集耗时 | {test_secs} s |",
        f"| 跨包依赖边 | {cross} |",
        f"| 循环依赖组（>1 模块） | {len(comps)} |",
        "",
        "## 最大文件 top 10",
        "",
        "| 行数 | 文件 |",
        "|---:|---|",
    ]
    lines += [f"| {n} | `{p}` |" for n, p in rows[:10]]
    lines += ["", "## 循环依赖组", ""]
    if comps:
        for comp in comps:
            lines.append(f"- {len(comp)} 模块：`" + "`, `".join(sorted(comp)) + "`")
    else:
        lines.append("- 无")
    lines += ["", "## 复现", "", "```bash", "PYTHONPATH=src python scripts/baseline_report.py", "```", ""]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--write", action="store_true")
    args = parser.parse_args()
    report = build_report()
    if args.write:
        OUT.parent.mkdir(parents=True, exist_ok=True)
        OUT.write_text(report, encoding="utf-8")
        print(f"已写入 {OUT.relative_to(ROOT)}")
    else:
        print(report)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
