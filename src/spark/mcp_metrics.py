"""MCP 启动耗时的轻量统计。

只保存最近 N 次采样，不写磁盘、不上报；目的是让 ``/api/config`` 能回答
"这台机器上 MCP 冷启动有多慢"，而不是再凭感觉说"有点慢"。
"""

from __future__ import annotations

import math

DEFAULT_BOOT_SAMPLES = 50


def summarize_latencies(samples: list[float]) -> dict[str, float | int | None]:
    """返回 last / p50 / p95 / samples，单位毫秒。

    样本为空时三个数值都是 ``None``，前端据此隐藏指标；p95 用最近秩
    （nearest-rank），小样本不会因为插值给出不存在的数字。
    """

    values = sorted(float(x) for x in samples if x is not None and float(x) >= 0)
    if not values:
        return {"last_ms": None, "p50_ms": None, "p95_ms": None, "samples": 0}

    def nearest_rank(percent: float) -> float:
        index = max(0, min(len(values) - 1, math.ceil(percent / 100.0 * len(values)) - 1))
        return round(values[index], 1)

    return {
        "last_ms": round(values[-1], 1),
        "p50_ms": nearest_rank(50),
        "p95_ms": nearest_rank(95),
        "samples": len(values),
    }
