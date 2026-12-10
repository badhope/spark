"""模型记分牌：真实调用行 → 每个模型的 TTFT p50/p95，以及路由重排依据。

Phase 2 的延迟门禁要求“数字能追到文件”。这里守住三件事：

1. 没有样本的模型不显示 0ms，而是 ``None``；
2. 分位数只返回真实观测值（最近秩），不插值；
3. 记分牌只重排同一能力档内的候选，不会把 code 任务降级到成本档。
"""
from __future__ import annotations

from pathlib import Path

from spark.providers.routing import decide_tier
from spark.providers.scoreboard import (
    ModelScore,
    Scoreboard,
    build_scoreboard,
    percentile,
    rank_candidates,
)
from spark.store import SessionStore


def _rows() -> list[dict]:
    return [
        {"model": "fast", "provider": "p", "ttft_ms": 400, "latency_ms": 1200, "total_tokens": 100, "cost_usd": 0.01},
        {"model": "fast", "provider": "p", "ttft_ms": 600, "latency_ms": 1400, "total_tokens": 200, "cost_usd": 0.02},
        {"model": "slow", "provider": "p", "ttft_ms": 5000, "latency_ms": 9000, "total_tokens": 300, "cost_usd": 0.03},
        {"model": "legacy", "provider": "p", "ttft_ms": 0, "latency_ms": 800, "total_tokens": 50, "cost_usd": None},
    ]


def test_percentile_returns_observed_values() -> None:
    assert percentile([], 0.5) is None
    assert percentile([100], 0.95) == 100
    values = [10, 20, 30, 40]
    assert percentile(values, 0.5) == 30.0
    assert percentile(values, 0.95) == 40


def test_build_scoreboard_keeps_unmeasured_models_visible() -> None:
    board = build_scoreboard(_rows())
    by_model = board.by_model()
    assert by_model["fast"].samples == 2
    assert by_model["fast"].ttft_p50_ms == 600
    assert by_model["legacy"].ttft_samples == 0
    assert by_model["legacy"].ttft_p50_ms is None, "no TTFT sample must not become 0ms"
    assert by_model["legacy"].samples == 1
    # Ordered by measured TTFT, unmeasured last.
    assert [m.model for m in board.models][0] == "fast"
    assert board.models[-1].model == "legacy"
    capped = build_scoreboard(_rows() * 5, window=2)
    assert capped.by_model()["fast"].samples == 2, "per-model window must be honoured"


def test_rank_candidates_reports_reason_and_keeps_order_for_unmeasured() -> None:
    board = build_scoreboard(_rows())
    ranked = rank_candidates(["slow", "legacy", "fast"], board)
    assert ranked[0][0] == "fast"
    assert "ttft_p50=600ms" in ranked[0][1]
    assert ranked[1][0] == "slow"
    assert ranked[-1][0] == "legacy"
    assert "latency_p50=800ms" in ranked[-1][1], "without TTFT fall back to total latency, labelled honestly"


def test_decide_tier_uses_scoreboard_within_same_class_only() -> None:
    board = Scoreboard(
        models=[
            ModelScore(model="glm_45", samples=3, ttft_p50_ms=800),
            ModelScore(model="kimi_k2", samples=3, ttft_p50_ms=3000),
        ]
    )
    available = {"glm_45", "kimi_k2", "deepseek_thinking"}
    baseline = decide_tier(task_type="code", available=available)
    measured = decide_tier(task_type="code", available=available, scoreboard=board)
    assert baseline.tier.cls == measured.tier.cls == "capability"
    assert "ttft_p50=" in measured.reason
    # kimi_k2 is measured slower, so the faster measured tier wins.
    assert measured.tier.id == "glm_45"


def test_scoreboard_rows_round_trip_through_store(tmp_path: Path) -> None:
    store = SessionStore(tmp_path / "s.db")
    sid = store.create_session(tmp_path, "m")
    store.append_token_usage(
        sid,
        None,
        10,
        5,
        0,
        model="glm-5.3-flash",
        provider="openai_compat",
        latency_ms=2400,
        ttft_ms=900,
        source="reported",
    )
    rows = store.recent_model_calls()
    assert rows and rows[0]["ttft_ms"] == 900
    board = build_scoreboard(rows)
    assert board.by_model()["glm-5.3-flash"].ttft_p50_ms == 900


def test_checked_in_scoreboard_evidence_is_consistent() -> None:
    """仓库里的基准记分牌不能和证据文件脱节，也不能把失败窗口写成达标。"""
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    board = json.loads((root / "evals/models/scoreboard.json").read_text(encoding="utf-8"))
    by_model = {item["model"]: item for item in board["models"]}
    agnes = by_model["agnes-3.0-flash"]
    assert agnes["samples"] == 30
    assert agnes["ttft_p50_ms"] <= 2500 and agnes["ttft_p95_ms"] <= 6000
    glm = [item for item in board["models"] if item["model"] == "glm-5.3-flash"]
    assert all(item["ttft_p50_ms"] > 2500 for item in glm), "a failing window must not be relabelled"
    local = board["local"]
    assert local["passed"] < 8 and local["under_60s"] == 0, "local gate must stay failed until remeasured"
