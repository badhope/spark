"""ast-grep 结构化搜索（CP-03）。

正则只能匹配文本；ast-grep 用语法树模式匹配，适合“找出所有调用 X 的位置”
和跨文件重构前的定位。Spark 不内嵌 ast-grep，也不把它伪装成只读工具：

* 二进制由用户安装（npm / cargo / brew），本工具只负责调用；
* 找不到二进制时返回可执行的安装提示，而不是静默回退到 grep；
* 工具会启动外部进程，因此进入 ``EXECUTE_TOOLS``，在 non-full-auto 下审批。
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

from pydantic import BaseModel, Field

from spark.models import ToolResult
from spark.sandbox import WorkdirSandbox

_INSTALL_HINT = (
    "ast-grep not found. Install it with `npm install -g @ast-grep/cli`, "
    "`cargo install ast-grep`, or `brew install ast-grep`, then retry."
)
_MAX_PATTERN_CHARS = 2_000
_MAX_RESULTS = 200


class AstGrepArgs(BaseModel):
    pattern: str = Field(min_length=1, max_length=_MAX_PATTERN_CHARS)
    lang: str
    path: str = "."
    max_results: int = Field(default=50, ge=1, le=_MAX_RESULTS)


def _binary() -> str | None:
    """Prefer ast-grep; accept ``sg`` only when its version says ast-grep.

    Linux shadows ``sg`` with setgroups, so blindly running ``sg`` would execute
    an unrelated binary. Version probing keeps that from happening.
    """

    direct = shutil.which("ast-grep")
    if direct:
        return direct
    candidate = shutil.which("sg")
    if not candidate:
        return None
    try:
        proc = subprocess.run(
            [candidate, "--version"], capture_output=True, text=True, timeout=5
        )
        output = f"{proc.stdout}\n{proc.stderr}".lower()
        if "ast-grep" in output:
            return candidate
    except (OSError, subprocess.SubprocessError):
        return None
    return None


def _relative(path: str, root: Path) -> str:
    try:
        return os.path.relpath(path, root)
    except ValueError:
        return path


def _normalize(record: dict, root: Path) -> dict:
    rng = record.get("range") or {}
    start = rng.get("start") or {}
    end = rng.get("end") or {}
    file_path = str(record.get("file") or "")
    return {
        "file": _relative(file_path, root),
        "line": int(start.get("line") or 0) + 1,
        "column": int(start.get("column") or 0) + 1,
        "end_line": int(end.get("line") or 0) + 1,
        "text": str(record.get("lines") or record.get("text") or "")[:500],
        "meta_variables": record.get("metaVariables") or {},
    }


def ast_grep_tool(sandbox: WorkdirSandbox, args: AstGrepArgs) -> ToolResult:
    binary = _binary()
    if binary is None:
        return ToolResult(
            ok=False,
            payload={"error": _INSTALL_HINT, "install": "npm i -g @ast-grep/cli"},
        )
    try:
        target = sandbox.resolve(args.path)
    except Exception as exc:  # noqa: BLE001 - path escape is a policy refusal
        return ToolResult(ok=False, payload={"error": str(exc)})
    if not target.exists():
        return ToolResult(ok=False, payload={"error": f"path not found: {args.path}"})

    command = [
        binary,
        "run",
        "--pattern",
        args.pattern,
        "--lang",
        args.lang,
        "--json=stream",
        str(target),
    ]
    try:
        proc = subprocess.run(
            command,
            cwd=str(sandbox.root),
            capture_output=True,
            text=True,
            timeout=30,
        )
    except subprocess.TimeoutExpired:
        return ToolResult(ok=False, payload={"error": "ast-grep timed out after 30s"})
    except OSError as exc:
        return ToolResult(ok=False, payload={"error": f"could not run ast-grep: {exc}"})

    records: list[dict] = []
    bad_lines = 0
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            parsed = json.loads(line)
        except ValueError:
            bad_lines += 1
            continue
        if isinstance(parsed, dict):
            records.append(_normalize(parsed, sandbox.root))

    # ast-grep exits 1 when the pattern has no matches; that is not a failure.
    if proc.returncode not in (0, 1):
        detail = (proc.stderr or proc.stdout or "").strip()[-1000:]
        return ToolResult(
            ok=False,
            payload={"error": f"ast-grep exited {proc.returncode}: {detail}"},
        )
    if bad_lines and not records:
        return ToolResult(
            ok=False,
            payload={"error": "ast-grep returned non-JSON output", "detail": proc.stdout[-1000:]},
        )

    truncated = len(records) > args.max_results
    matches = records[: args.max_results]
    return ToolResult(
        ok=True,
        payload={
            "matches": matches,
            "count": len(matches),
            "truncated": truncated,
            "lang": args.lang,
            "pattern": args.pattern,
            "binary": Path(binary).name,
            **({"note": "no matches; try a wider pattern or another language"} if not matches else {}),
        },
    )
