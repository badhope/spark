"""本地模型记分牌：用真实调用记录回答“哪个模型快、贵不贵”。

设计约束：

* 只读本地 SQLite 的 ``token_usage``，不联网、不上传、不猜价格；
* 没有样本的模型不伪造 0ms，而是 ``samples=0`` 且分位数为 ``None``；
* p50/p95 用最近 N 次真实调用（默认 200），样本少时给最近秩，不插值；
* 记分牌只影响候选排序，不改变“用户显式指定的模型优先”。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

DEFAULT_SAMPLE_LIMIT = 200


def percentile(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile, rounding half up.

    Every returned number is an observed value (no interpolation). Rounding
    up makes even-sized samples pick the slower of the two middle values, so a
    latency gate is never flattered by the sample size.
    """
    if not values:
        return None
    ordered = sorted(values)
    index = max(0, min(len(ordered) - 1, int(q * (len(ordered) - 1) + 0.5)))
    return round(float(ordered[index]), 1)


@dataclass
class ModelScore:
    model: str
    provider: str = ""
    samples: int = 0
    ttft_samples: int = 0
    ttft_p50_ms: float | None = None
    ttft_p95_ms: float | None = None
    latency_p50_ms: float | None = None
    latency_p95_ms: float | None = None
    avg_total_tokens: float | None = None
    cost_usd: float | None = None
    priced_calls: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "provider": self.provider,
            "samples": self.samples,
            "ttft_samples": self.ttft_samples,
            "ttft_p50_ms": self.ttft_p50_ms,
            "ttft_p95_ms": self.ttft_p95_ms,
            "latency_p50_ms": self.latency_p50_ms,
            "latency_p95_ms": self.latency_p95_ms,
            "avg_total_tokens": self.avg_total_tokens,
            "cost_usd": self.cost_usd,
            "priced_calls": self.priced_calls,
        }


@dataclass
class Scoreboard:
    models: list[ModelScore] = field(default_factory=list)
    window: int = DEFAULT_SAMPLE_LIMIT
    calls: int = 0

    def by_model(self) -> dict[str, ModelScore]:
        return {item.model: item for item in self.models}

    def to_dict(self) -> dict[str, Any]:
        return {
            "version": 1,
            "window_per_model": self.window,
            "calls": self.calls,
            "models": [item.to_dict() for item in self.models],
        }


def build_scoreboard(rows: Iterable[dict[str, Any]], *, window: int = DEFAULT_SAMPLE_LIMIT) -> Scoreboard:
    """Aggregate newest-first call rows into one score per model.

    ``rows`` must already be bounded by the caller; this function does not
    touch the database and is trivially testable.
    """
    grouped: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        model = str(row.get("model") or "").strip()
        if not model:
            continue
        bucket = grouped.setdefault(model, [])
        if len(bucket) < max(1, window):
            bucket.append(row)

    scores: list[ModelScore] = []
    for model, items in grouped.items():
        ttfts = [float(r["ttft_ms"]) for r in items if int(r.get("ttft_ms") or 0) > 0]
        latencies = [float(r["latency_ms"]) for r in items if int(r.get("latency_ms") or 0) > 0]
        tokens = [float(r["total_tokens"]) for r in items if int(r.get("total_tokens") or 0) > 0]
        priced = [r for r in items if r.get("cost_usd") is not None]
        score = ModelScore(
            model=model,
            provider=str(items[0].get("provider") or ""),
            samples=len(items),
            ttft_samples=len(ttfts),
            ttft_p50_ms=percentile(ttfts, 0.50),
            ttft_p95_ms=percentile(ttfts, 0.95),
            latency_p50_ms=percentile(latencies, 0.50),
            latency_p95_ms=percentile(latencies, 0.95),
            avg_total_tokens=round(sum(tokens) / len(tokens), 1) if tokens else None,
            cost_usd=(
                round(sum(float(r.get("cost_usd") or 0.0) for r in priced), 6)
                if priced
                else None
            ),
            priced_calls=len(priced),
        )
        scores.append(score)

    # Fastest measured TTFT first; unmeasured models last but still visible.
    scores.sort(
        key=lambda s: (
            s.ttft_p50_ms is None,
            s.ttft_p50_ms if s.ttft_p50_ms is not None else 0.0,
            -s.samples,
        )
    )
    return Scoreboard(models=scores, window=window, calls=sum(s.samples for s in scores))


def rank_candidates(
    candidates: Iterable[str],
    board: Scoreboard | None,
    *,
    prefer: str = "latency",
) -> list[tuple[str, str]]:
    """Order model candidates and attach a human-readable reason.

    ``prefer="latency"`` puts measured fast models first. ``prefer="cost"``
    sorts by measured accumulated cost per call instead. A model without
    samples keeps its original relative order and gets ``unmeasured``.
    """
    ordered = list(candidates)
    if not board:
        return [(model, "no-scoreboard") for model in ordered]
    scores = board.by_model()

    def key(item: tuple[int, str]) -> tuple[Any, ...]:
        index, model = item
        score = scores.get(model)
        if score is None or not score.samples:
            return (2, index)
        if prefer == "cost" and score.cost_usd is not None and score.samples:
            return (0, score.cost_usd / max(1, score.samples), index)
        if score.ttft_p50_ms is None:
            return (1, score.latency_p50_ms or 0.0, index)
        return (0, score.ttft_p50_ms, index)

    ranked = sorted(enumerate(ordered), key=key)
    result: list[tuple[str, str]] = []
    for _, model in ranked:
        score = scores.get(model)
        if score is None or not score.samples:
            result.append((model, "unmeasured"))
        elif score.ttft_p50_ms is not None:
            result.append(
                (model, f"ttft_p50={score.ttft_p50_ms:.0f}ms samples={score.samples}")
            )
        else:
            result.append((model, f"latency_p50={score.latency_p50_ms or 0:.0f}ms samples={score.samples}"))
    return result
