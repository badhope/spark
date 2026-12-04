"""W5 agent-session ownership, lease and quota contracts."""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from spark.control.app import create_app
from spark.control.models import AgentQuota
from spark.control.settings import ControlSettings


@pytest.fixture()
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("SPARK_PROVIDER__NAME", "mock")
    monkeypatch.setenv("SPARK_PROVIDER__MODEL", "mock-model")
    settings = ControlSettings(
        database_url=f"sqlite:///{(tmp_path / 'control.db').as_posix()}",
        auth_mode="dev",
        allow_dev_auth=True,
        agent_workdir=str(tmp_path / "agent-work"),
        agent_session_db=str(tmp_path / "agent.db"),
    )
    with TestClient(create_app(settings)) as test_client:
        yield test_client


def _session(sid: str, **extra):
    return {
        "id": sid,
        "owner_id": "dev",
        "workdir": "/tmp/work",
        "model": "mock-model",
        "title": "t",
        **extra,
    }


def test_register_list_and_lease(client: TestClient) -> None:
    created = client.post("/api/v1/agent/sessions", json=_session("sess-0001"))
    assert created.status_code == 201, created.text
    assert created.json()["status"] == "active"

    listing = client.get("/api/v1/agent/sessions")
    assert [row["id"] for row in listing.json()] == ["sess-0001"]

    lease = client.post(
        "/api/v1/agent/sessions/sess-0001/lease",
        json={"worker_id": "w1", "ttl_seconds": 30, "tokens": 10, "cost_usd": 0.01},
    )
    assert lease.status_code == 200, lease.text
    assert lease.json()["worker_id"] == "w1"

    conflict = client.post(
        "/api/v1/agent/sessions/sess-0001/lease",
        json={"worker_id": "w2", "ttl_seconds": 30},
    )
    assert conflict.status_code == 409

    quota = client.get("/api/v1/agent/quota").json()
    assert quota["active_sessions"] == 1
    assert quota["used_tokens"] == 10

    released = client.delete("/api/v1/agent/sessions/sess-0001/lease", params={"worker_id": "w1"})
    assert released.status_code == 204
    assert client.get("/api/v1/agent/sessions/sess-0001").json()["lease_owner"] == ""


def test_concurrent_session_quota_returns_429(client: TestClient) -> None:
    with client.app.state.db.session() as db:
        db.add(
            AgentQuota(
                tenant_id="default",
                max_active_sessions=1,
                daily_tokens=1_000_000,
                daily_cost_usd=100.0,
                lease_ttl_seconds=30,
            )
        )
        db.commit()
    assert client.post("/api/v1/agent/sessions", json=_session("sess-0001")).status_code == 201
    denied = client.post("/api/v1/agent/sessions", json=_session("sess-0002"))
    assert denied.status_code == 429
    assert "Retry-After" in denied.headers


def test_daily_token_quota_returns_429(client: TestClient) -> None:
    with client.app.state.db.session() as db:
        db.add(
            AgentQuota(
                tenant_id="default",
                max_active_sessions=50,
                daily_tokens=10,
                daily_cost_usd=100.0,
                lease_ttl_seconds=30,
            )
        )
        db.commit()
    client.post("/api/v1/agent/sessions", json=_session("sess-0001"))
    denied = client.post(
        "/api/v1/agent/sessions/sess-0001/lease",
        json={"worker_id": "w1", "tokens": 11},
    )
    assert denied.status_code == 429


def test_two_tenants_can_run_fifty_sessions_each(client: TestClient) -> None:
    from spark.control.models import Tenant

    with client.app.state.db.session() as db:
        db.add(
            Tenant(
                id="other",
                slug="other",
                name="Other",
                status="active",
                created_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
                updated_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc),
            )
        )
        db.commit()
    other = {"X-Spark-Tenant": "other"}
    for tenant, headers in (("default", {}), ("other", other)):
        for i in range(50):
            response = client.post(
                "/api/v1/agent/sessions",
                json=_session(f"{tenant}-{i:04d}"),
                headers=headers,
            )
            assert response.status_code == 201, (tenant, i, response.text)
    # Each tenant sees exactly its own 50; a 51st session is refused.
    assert len(client.get("/api/v1/agent/sessions").json()) == 50
    assert len(client.get("/api/v1/agent/sessions", headers=other).json()) == 50
    denied = client.post("/api/v1/agent/sessions", json=_session("over-quota"), headers=other)
    assert denied.status_code == 429


def test_lease_takeover_after_ttl(client: TestClient) -> None:
    import time

    client.post("/api/v1/agent/sessions", json=_session("sess-lease"))
    first = client.post(
        "/api/v1/agent/sessions/sess-lease/lease",
        json={"worker_id": "w1", "ttl_seconds": 1},
    )
    assert first.status_code == 200
    time.sleep(1.1)
    second = client.post(
        "/api/v1/agent/sessions/sess-lease/lease",
        json={"worker_id": "w2", "ttl_seconds": 30},
    )
    assert second.status_code == 200, second.text
    assert second.json()["worker_id"] == "w2"
