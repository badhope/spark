#!/usr/bin/env python3
"""模型矩阵跑批：同一个 OpenAI 兼容端点上，逐个模型跑同一组任务。

为什么需要它：Spark 只保留一条 OpenAI 兼容通道，模型质量差异就变成
唯一变量。没有矩阵，路由、预设默认值、失败回退都只能靠猜。

任务集（全部走 /v1/chat/completions，不依赖任何厂商 SDK）：

1. ``basic``      一句话回答，测可用性与首 token 延迟
2. ``tool``       强制调用 ``write_file``，校验 tool_calls 结构是否合规
3. ``json``       要求只输出 JSON，校验能否被 ``json.loads`` 解析
4. ``long``       6000+ 字上下文里找暗号，测长文不丢关键信息
5. ``follow``     多轮系统约束（答复必须含指定标记），测指令跟随

输出：Markdown 表 + JSON 明细，速率/耗时/失败原因一目了然。

用法::

    SPARK_MATRIX_BASE=https://xingji.badhope.top/v1 \
    SPARK_MATRIX_KEY=sk-... \
    python3 scripts/model_matrix.py --models glm-4.5-flash deepseek-v4-pro
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import time
from dataclasses import dataclass, field
from pathlib import Path

import requests

BASE = os.environ.get("SPARK_MATRIX_BASE", "").rstrip("/")
KEY = os.environ.get("SPARK_MATRIX_KEY", "")
TIMEOUT = float(os.environ.get("SPARK_MATRIX_TIMEOUT", "120"))

WRITE_TOOL = {
    "type": "function",
    "function": {
        "name": "write_file",
        "description": "Write a UTF-8 file inside the workspace.",
        "parameters": {
            "type": "object",
            "properties": {
                "path": {"type": "string"},
                "content": {"type": "string"},
            },
            "required": ["path", "content"],
        },
    },
}

LONG_TEXT = ("编码规范第 {i} 条：提交前必须运行测试。" * 200) + "\n暗号是 SPARK-MATRIX-7。\n" + (
    "发布流程第 {i} 步：先备份再变更。" * 200
)


@dataclass
class Result:
    task: str
    ok: bool
    ms: int = 0
    detail: str = ""
    extra: dict = field(default_factory=dict)


def _post(model: str, payload: dict, *, retries: int = 2) -> dict:
    """一次请求；网络抖动/5xx 退避重试，4xx 直接失败（重试也没用）。"""
    body = {"model": model, **payload}
    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            resp = requests.post(
                f"{BASE}/chat/completions",
                headers={"Authorization": f"Bearer {KEY}", "Content-Type": "application/json"},
                json=body,
                timeout=TIMEOUT,
            )
            if resp.status_code >= 500:
                raise RuntimeError(f"HTTP {resp.status_code}: {resp.text[:160]}")
            if resp.status_code >= 400:
                raise ValueError(f"HTTP {resp.status_code}: {resp.text[:160]}")
            return resp.json()
        except ValueError:
            raise
        except (requests.RequestException, RuntimeError) as exc:
            last = exc
            if attempt < retries:
                time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"{last} (retried {retries}x)")


def _message(data: dict) -> dict:
    return (data.get("choices") or [{}])[0].get("message") or {}


def run_basic(model: str) -> Result:
    started = time.monotonic()
    data = _post(model, {"messages": [{"role": "user", "content": "只回复两个字母：OK"}], "max_tokens": 256})
    ms = int((time.monotonic() - started) * 1000)
    text = str(_message(data).get("content") or "").strip()
    return Result("basic", bool(text), ms, text[:60], {"usage": data.get("usage")})


def run_tool(model: str) -> Result:
    started = time.monotonic()
    data = _post(
        model,
        {
            "messages": [
                {"role": "system", "content": "你要用工具，不要只用文字回答。"},
                {"role": "user", "content": "把 hello 写进 out.txt，然后结束。"},
            ],
            "tools": [WRITE_TOOL],
            "tool_choice": "required",
            "max_tokens": 512,
        },
    )
    ms = int((time.monotonic() - started) * 1000)
    calls = _message(data).get("tool_calls") or []
    if not calls:
        return Result("tool", False, ms, "no tool_calls")
    fn = calls[0].get("function") or {}
    if fn.get("name") != "write_file":
        return Result("tool", False, ms, f"wrong function: {fn.get('name')}")
    try:
        args = json.loads(fn.get("arguments") or "{}")
    except ValueError:
        return Result("tool", False, ms, "arguments not JSON")
    ok = args.get("path") == "out.txt" and "hello" in str(args.get("content") or "")
    return Result("tool", ok, ms, json.dumps(args, ensure_ascii=False)[:80])


def run_json(model: str) -> Result:
    started = time.monotonic()
    data = _post(
        model,
        {
            "messages": [
                {"role": "system", "content": "只输出 JSON，不要代码围栏，不要解释。"},
                {"role": "user", "content": '按 {"city": string, "temp_c": number} 输出潮州今天的温度，随意取值。'},
            ],
            "max_tokens": 512,
        },
    )
    ms = int((time.monotonic() - started) * 1000)
    text = str(_message(data).get("content") or "").strip()
    text = text.removeprefix("```json").removeprefix("```").removesuffix("```").strip()
    try:
        obj = json.loads(text)
    except ValueError:
        return Result("json", False, ms, text[:60])
    ok = isinstance(obj.get("city"), str) and isinstance(obj.get("temp_c"), (int, float))
    return Result("json", ok, ms, json.dumps(obj, ensure_ascii=False)[:60])


def run_long(model: str) -> Result:
    started = time.monotonic()
    text = LONG_TEXT.replace("{i}", "1")
    data = _post(
        model,
        {
            "messages": [
                {"role": "system", "content": "只依据用户给出的材料回答，不要猜测。"},
                {"role": "user", "content": text + "\n\n材料里的暗号是什么？只回复暗号本身。"},
            ],
            "max_tokens": 256,
        },
    )
    ms = int((time.monotonic() - started) * 1000)
    answer = str(_message(data).get("content") or "")
    ok = "SPARK-MATRIX-7" in answer
    return Result("long", ok, ms, answer.strip()[:60], {"prompt_chars": len(text)})


def run_follow(model: str) -> Result:
    started = time.monotonic()
    messages = [
        {"role": "system", "content": "每次回答的第一句必须以 [SPARK] 开头，且只回答一句。"},
        {"role": "user", "content": "介绍你自己。"},
    ]
    first = _post(model, {"messages": messages, "max_tokens": 256})
    a1 = str(_message(first).get("content") or "").strip()
    messages += [
        {"role": "assistant", "content": a1},
        {"role": "user", "content": "再说一遍，换个说法。"},
    ]
    second = _post(model, {"messages": messages, "max_tokens": 256})
    a2 = str(_message(second).get("content") or "").strip()
    ms = int((time.monotonic() - started) * 1000)
    ok = a1.startswith("[SPARK]") and a2.startswith("[SPARK]")
    return Result("follow", ok, ms, f"{a1[:30]} | {a2[:30]}", {"turns": 2})


TASKS = (run_basic, run_tool, run_json, run_long, run_follow)


def run_model(model: str) -> list[Result]:
    out: list[Result] = []
    for fn in TASKS:
        try:
            out.append(fn(model))
        except Exception as exc:  # noqa: BLE001 — 单任务失败不该拖垮整批
            out.append(Result(fn.__name__.removeprefix("run_"), False, 0, f"error: {exc}"[:120]))
        time.sleep(2.0)  # 端点对连续请求很敏感，留出间隔减少误判
    return out


def to_markdown(rows: dict[str, list[Result]], models: list[str]) -> str:
    names = [t.__name__.removeprefix("run_") for t in TASKS]
    lines = ["| 模型 | " + " | ".join(names) + " | 平均耗时 | 通过率 |", "|" + "---|" * (len(names) + 3)]
    for model in models:
        results = rows[model]
        cells = []
        for name in names:
            r = next((x for x in results if x.task == name), None)
            cells.append("—" if r is None else ("✅" if r.ok else f"❌ {r.detail[:24]}"))
        avg = int(statistics.mean([r.ms for r in results if r.ms])) if any(r.ms for r in results) else 0
        rate = f"{sum(1 for r in results if r.ok)}/{len(results)}"
        lines.append(f"| `{model}` | " + " | ".join(cells) + f" | {avg}ms | {rate} |")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--models", nargs="*", default=[])
    parser.add_argument("--models-file", default="")
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    if not BASE or not KEY:
        raise SystemExit("需要 SPARK_MATRIX_BASE 与 SPARK_MATRIX_KEY")

    models = list(args.models)
    if args.models_file:
        models += [line.strip() for line in Path(args.models_file).read_text(encoding="utf-8").splitlines() if line.strip()]
    if not models:
        listing = requests.get(f"{BASE}/models", headers={"Authorization": f"Bearer {KEY}"}, timeout=30).json()
        models = [m["id"] for m in listing.get("data") or []]
    if not models:
        raise SystemExit("没有可测模型")

    rows: dict[str, list[Result]] = {}
    for model in models:
        rows[model] = run_model(model)
        ok = sum(1 for r in rows[model] if r.ok)
        print(f"{model}: {ok}/{len(rows[model])}", flush=True)

    markdown = to_markdown(rows, models)
    payload = {
        model: [{"task": r.task, "ok": r.ok, "ms": r.ms, "detail": r.detail, **r.extra} for r in rows[model]]
        for model in models
    }
    if args.out:
        out = Path(args.out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            f"# 模型矩阵 {time.strftime('%Y-%m-%d %H:%M')}\n\n端点 `{BASE}`，{len(models)} 个模型 × {len(TASKS)} 项任务。\n\n{markdown}\n",
            encoding="utf-8",
        )
        out.with_suffix(".json").write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"wrote {out}")
    print(markdown)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
