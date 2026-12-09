"""
Tests for Phase 6 failure simulation.

NOTE: /chaos/service-crash is deliberately NOT tested here. It calls
os._exit(1), which would kill the pytest process itself. That endpoint is
verified manually (see docs/INCIDENT_SCENARIOS.md) by running the app for
real and confirming Docker's restart policy brings it back.
"""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.db.database import Base, engine
from app.db import models  # noqa: F401
from app.core.chaos import reset as reset_chaos


@pytest.fixture(scope="module")
def client():
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c
    Base.metadata.drop_all(bind=engine)


@pytest.fixture(autouse=True)
def _reset_chaos_state():
    """Every test starts and ends with chaos state cleared, so tests
    can't leak failure modes into each other."""
    reset_chaos()
    yield
    reset_chaos()


def test_db_unavailable_returns_503(client):
    client.post("/chaos/db-unavailable", json={"enable": True})
    resp = client.post("/orders")
    assert resp.status_code == 503
    assert "database" in resp.json()["detail"].lower()


def test_db_unavailable_recovers_after_disable(client):
    client.post("/chaos/db-unavailable", json={"enable": True})
    assert client.post("/orders").status_code == 503

    client.post("/chaos/db-unavailable", json={"enable": False})
    assert client.post("/orders").status_code == 201


def test_error_storm_at_full_rate_always_fails(client):
    client.post("/chaos/error-storm", json={"rate": 1.0})
    resp = client.post("/orders")
    assert resp.status_code == 500


def test_error_storm_at_zero_rate_never_fails(client):
    client.post("/chaos/error-storm", json={"rate": 0.0})
    for _ in range(5):
        assert client.post("/orders").status_code == 201


def test_slow_query_increases_latency(client):
    client.post("/chaos/slow-query", json={"milliseconds": 200})
    order = client.post("/orders").json()

    import time
    start = time.perf_counter()
    resp = client.get(f"/orders/{order['id']}")
    elapsed = time.perf_counter() - start

    assert resp.status_code == 200
    assert elapsed >= 0.2  # at least the injected delay


def test_external_api_failure_returns_502(client):
    order = client.post("/orders").json()
    client.post("/chaos/external-api-failure", json={"enable": True})

    resp = client.post(f"/orders/{order['id']}/ship")
    assert resp.status_code == 502


def test_external_api_failure_disabled_ships_successfully(client):
    order = client.post("/orders").json()
    client.post("/chaos/external-api-failure", json={"enable": False})

    resp = client.post(f"/orders/{order['id']}/ship")
    assert resp.status_code == 200
    assert resp.json()["status"] == "shipped"


def test_disk_usage_simulation_appears_in_metrics(client):
    client.post("/chaos/disk-usage", json={"percent": 92.5})
    metrics_text = client.get("/metrics").text
    assert "disk_usage_percent_simulated 92.5" in metrics_text


def test_memory_spike_respects_hard_cap(client):
    resp = client.post("/chaos/memory-spike", json={"megabytes": 99999})
    assert resp.status_code == 422  # Pydantic rejects it, over the cap


def test_cpu_spike_respects_hard_cap(client):
    resp = client.post("/chaos/cpu-spike", json={"seconds": 999})
    assert resp.status_code == 422


def test_high_latency_actually_delays_response(client):
    client.post("/chaos/high-latency", json={"milliseconds": 150})

    import time
    start = time.perf_counter()
    resp = client.get("/health/live")
    elapsed = time.perf_counter() - start

    assert resp.status_code == 200
    assert elapsed >= 0.15


def test_memory_spike_and_clear_round_trip(client):
    client.post("/chaos/memory-spike", json={"megabytes": 10})
    state = client.get("/chaos").json()
    assert state["memory_hog_mb"] == 10

    client.post("/chaos/memory-clear")
    state = client.get("/chaos").json()
    assert state["memory_hog_mb"] == 0


def test_cpu_spike_blocks_for_requested_duration(client):
    import time
    start = time.perf_counter()
    resp = client.post("/chaos/cpu-spike", json={"seconds": 0.2})
    elapsed = time.perf_counter() - start

    assert resp.status_code == 200
    assert elapsed >= 0.2


def test_disk_usage_below_threshold_resolves_incident(client):
    # First cross the threshold to open an incident...
    client.post("/chaos/disk-usage", json={"percent": 95})
    # ...then drop back below it, which should resolve that incident.
    client.post("/chaos/disk-usage", json={"percent": 20})

    resolved = client.get(
        "/incidents", params={"status": "resolved", "service": "opsguardian-api"}
    ).json()
    assert any("Disk usage above 90%" in i["description"] for i in resolved)
    client.post("/chaos/db-unavailable", json={"enable": True})
    client.post("/chaos/error-storm", json={"rate": 1.0})

    client.post("/chaos/reset")

    state = client.get("/chaos").json()
    assert state["db_unavailable"] is False
    assert state["error_storm_rate"] == 0.0
