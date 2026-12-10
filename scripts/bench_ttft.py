#!/usr/bin/env python3
"""Measure real streaming TTFT against an OpenAI-compatible endpoint.

Phase 2 的延迟门禁只认真实流式请求：这里不 mock、不复用历史数字。
每个样本记录 ``ttft_ms``（首个 delta）、``latency_ms``（流结束）、
``completion_tokens``（端点上报或粗略估算），并输出 p50/p95。

用法::

    SPARK_BENCH_KEY=... python3 scripts/bench_ttft.py \
        --base-url https://gateway.example/v1 --model glm-5.3-flash --samples 30 \
        --json-out /tmp/ttft.json

密钥只从环境变量读取，不写进 JSON、不打印。
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

PROMPTS = [
    "用一句话解释什么是幂等。",
    "把 'hello world' 反转并只输出结果。",
    "列出三个排查 500 错误的步骤，每步不超过十个字。",
    "用 Python 写一个判断回文串的函数，只给代码。",
    "解释 git rebase 和 merge 的区别，两句话。",
]


def percentile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(q * (len(ordered) - 1) + 0.5)))
    return round(ordered[index], 1)


def one_sample(base_url: str, model: str, api_key: str, prompt: str, timeout: float) -> dict:
    payload = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": True,
            "temperature": 0,
            "max_tokens": 64,
        }
    ).encode("utf-8")
    request = urllib.request.Request(
        base_url.rstrip("/") + "/chat/completions",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
            "Accept": "text/event-stream",
        },
        method="POST",
    )
    started = time.monotonic()
    ttft_ms: float | None = None
    text_parts: list[str] = []
    usage: dict = {}
    error = ""
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            for raw in response:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue
                data = line[5:].strip()
                if data == "[DONE]":
                    break
                try:
                    chunk = json.loads(data)
                except ValueError:
                    continue
                if chunk.get("usage"):
                    usage = chunk["usage"]
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                delta = choices[0].get("delta") or {}
                piece = delta.get("content") or delta.get("reasoning_content") or ""
                if piece:
                    if ttft_ms is None:
                        ttft_ms = round((time.monotonic() - started) * 1000, 1)
                    text_parts.append(piece)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        error = f"{type(exc).__name__}: {exc}"
    total_ms = round((time.monotonic() - started) * 1000, 1)
    return {
        "ttft_ms": ttft_ms,
        "latency_ms": total_ms,
        "chars": len("".join(text_parts)),
        "completion_tokens": int(usage.get("completion_tokens") or 0),
        "prompt_tokens": int(usage.get("prompt_tokens") or 0),
        "error": error,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--timeout", type=float, default=60.0)
    parser.add_argument("--json-out", default="")
    args = parser.parse_args(argv)

    api_key = os.environ.get("SPARK_BENCH_KEY", "").strip()
    if not api_key:
        print("SPARK_BENCH_KEY is required", file=sys.stderr)
        return 2

    samples: list[dict] = []
    for index in range(args.samples):
        prompt = PROMPTS[index % len(PROMPTS)]
        result = one_sample(args.base_url, args.model, api_key, prompt, args.timeout)
        result["index"] = index + 1
        samples.append(result)
        state = "ok" if result["ttft_ms"] is not None else "FAIL"
        print(
            f"[{index + 1}/{args.samples}] {state} "
            f"ttft={result['ttft_ms']}ms total={result['latency_ms']}ms"
            + (f" error={result['error']}" if result["error"] else "")
        )

    ok = [s for s in samples if s["ttft_ms"] is not None]
    ttfts = [float(s["ttft_ms"]) for s in ok]
    report = {
        "version": 1,
        "base_url": args.base_url,
        "model": args.model,
        "samples_requested": args.samples,
        "samples_ok": len(ok),
        "samples_failed": len(samples) - len(ok),
        "ttft_p50_ms": percentile(ttfts, 0.50) if ttfts else None,
        "ttft_p95_ms": percentile(ttfts, 0.95) if ttfts else None,
        "ttft_mean_ms": round(statistics.fmean(ttfts), 1) if ttfts else None,
        "latency_p50_ms": (
            percentile([float(s["latency_ms"]) for s in ok], 0.50) if ok else None
        ),
        "measured_at": int(time.time()),
        "samples": samples,
    }
    if args.json_out:
        Path(args.json_out).write_text(
            json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"wrote {args.json_out}")
    print(
        f"ok={report['samples_ok']}/{args.samples} "
        f"p50={report['ttft_p50_ms']}ms p95={report['ttft_p95_ms']}ms"
    )
    return 0 if report["samples_ok"] == args.samples else 1


if __name__ == "__main__":
    raise SystemExit(main())
