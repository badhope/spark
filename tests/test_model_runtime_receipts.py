from __future__ import annotations

from pathlib import Path

from spark.config import ModelProfile, SparkConfig, activate_model_profile
from spark.store import SessionStore
from spark.web.state import SparkWebState


def _profile(pid: str, name: str, model: str) -> ModelProfile:
    return ModelProfile(id=pid, name=name, provider="mock", base_url="", model=model)


def test_usage_records_real_call_chain_and_profile_rollup(tmp_path: Path) -> None:
    store = SessionStore(tmp_path / "usage.db")
    sid = store.create_session(tmp_path, "configured", model_profile_id="p1")
    store.append_token_usage(
        sid,
        1,
        100,
        20,
        0,
        model="actual-fallback",
        provider="openai_compat",
        profile_id="p1",
        fallback_from="configured",
        latency_ms=1100,
        cost_usd=0.001,
    )
    store.append_token_usage(
        sid,
        2,
        50,
        10,
        0,
        model="actual-fallback",
        provider="openai_compat",
        profile_id="p1",
        fallback_from="configured",
        latency_ms=2100,
        cost_usd=0.002,
        effort="high",
        effort_reason="complex",
    )
    rows = store.session_usage_by_profile(sid)
    assert len(rows) == 1
    row = rows[0]
    assert row["profile_id"] == "p1"
    assert row["calls"] == 2
    assert row["total_tokens"] == 180
    assert row["cost_usd"] == 0.003
    assert row["p95_latency_ms"] == 2100

    last = store.last_model_call(sid)
    assert last is not None
    assert last["model"] == "actual-fallback"
    assert last["fallback_from"] == "configured"
    assert last["effort"] == "high"
    assert last["effort_reason"] == "complex"
    assert last["profile_id"] == "p1"
    assert last["latency_ms"] == 2100
    store.close()


def test_session_binding_restores_profiled_loop_on_switch(tmp_path: Path) -> None:
    cfg = SparkConfig()
    cfg.provider.name = "mock"
    cfg.provider.model = "mock"
    p1 = _profile("p1", "Profile One", "model-one")
    p2 = _profile("p2", "Profile Two", "model-two")
    cfg.model_profiles = [p1, p2]
    cfg.active_profile_id = "p1"
    store = SessionStore(tmp_path / "sessions.db")
    state = SparkWebState(tmp_path, cfg, store)

    first = state.new_session_for("admin")
    assert store.get_session(first)["model_profile_id"] == "p1"

    activate_model_profile(cfg, p2)
    second = state.new_session_for("admin")
    assert store.get_session(second)["model_profile_id"] == "p2"
    assert state.loop.cfg.active_profile_id == "p2"

    assert state.switch_session(first)
    # The old session must not silently start answering with p2's model.
    assert state.loop.cfg.active_profile_id == "p1"
    assert state.loop.cfg.provider.model == "model-one"
    assert state.status()["model_runtime"]["profile_id"] == "p1"
    assert state.status()["model_runtime"]["profile_drift"] is False
    store.close()


def test_status_exposes_live_receipt_and_profile_cost(tmp_path: Path) -> None:
    cfg = SparkConfig()
    cfg.provider.name = "mock"
    cfg.provider.model = "mock"
    store = SessionStore(tmp_path / "status.db")
    state = SparkWebState(tmp_path, cfg, store)
    sid = state.new_session_for("admin")
    loop = state.loop
    loop._turn_effort = "high"
    loop._effort_reason = "complex"
    loop._last_model_call = {
        "profile_id": "p1",
        "configured_model": "primary",
        "actual_model": "fallback-model",
        "fallback_from": "primary",
        "key_slot": 3,
        "key_pool_size": 4,
        "latency_ms": 1200,
        "at": 1,
    }
    store.append_token_usage(
        sid,
        1,
        100,
        10,
        0,
        model="fallback-model",
        provider="mock",
        profile_id="p1",
        fallback_from="primary",
        latency_ms=1200,
        cost_usd=0.0005,
        effort="high",
        effort_reason="complex",
    )
    status = state.status(sid)
    runtime = status["model_runtime"]
    assert runtime["actual_model"] == "fallback-model"
    assert runtime["fallback_from"] == "primary"
    assert runtime["last_call"]["actual_model"] == "fallback-model"
    assert runtime["last_call"]["latency_ms"] == 1200
    assert runtime["last_call"]["key_slot"] == 3
    assert status["last_effort"] == "high"
    assert status["last_effort_reason"] == "complex"
    assert status["session_cost"]["by_profile"][0]["cost_usd"] == 0.0005
    store.close()
