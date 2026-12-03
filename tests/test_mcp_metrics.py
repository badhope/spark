from __future__ import annotations

from spark.mcp_metrics import summarize_latencies


def test_empty_samples() -> None:
    assert summarize_latencies([]) == {
        "last_ms": None,
        "p50_ms": None,
        "p95_ms": None,
        "samples": 0,
    }


def test_nearest_rank_p50_p95() -> None:
    stats = summarize_latencies([10, 20, 30, 40, 50])
    assert stats["samples"] == 5
    assert stats["last_ms"] == 50
    assert stats["p50_ms"] == 30
    # nearest-rank: ceil(0.95*5)=5 → 第 5 个
    assert stats["p95_ms"] == 50


def test_p95_ignores_invalid_samples_and_rounds() -> None:
    stats = summarize_latencies([12.34, -1, float("nan"), 15.678])
    assert stats["samples"] == 2
    assert stats["last_ms"] == 15.7
    assert stats["p95_ms"] == 15.7
