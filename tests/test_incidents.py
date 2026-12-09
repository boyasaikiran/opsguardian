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
    reset_chaos()
    yield
    reset_chaos()


def test_create_and_get_incident(client):
    resp = client.post(
        "/incidents",
        json={"service": "orders-api", "severity": "SEV2", "description": "Elevated latency"},
    )
    assert resp.status_code == 201
    incident = resp.json()
    assert incident["status"] == "open"
    assert incident["resolved_at"] is None

    get_resp = client.get(f"/incidents/{incident['id']}")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == incident["id"]


def test_get_nonexistent_incident_404(client):
    resp = client.get("/incidents/does-not-exist")
    assert resp.status_code == 404


def test_list_incidents_filters_by_status(client):
    client.post("/incidents", json={"service": "svc-a", "severity": "SEV3", "description": "minor issue"})
    open_list = client.get("/incidents", params={"status": "open"}).json()
    assert all(i["status"] == "open" for i in open_list)


def test_valid_status_transition_updates_incident(client):
    incident = client.post(
        "/incidents", json={"service": "svc-b", "severity": "SEV2", "description": "test transition"}
    ).json()

    resp = client.post(
        f"/incidents/{incident['id']}/events",
        json={"note": "Started investigating", "new_status": "investigating"},
    )
    assert resp.status_code == 201

    updated = client.get(f"/incidents/{incident['id']}").json()
    assert updated["status"] == "investigating"


def test_invalid_status_transition_rejected(client):
    incident = client.post(
        "/incidents", json={"service": "svc-c", "severity": "SEV2", "description": "test bad transition"}
    ).json()

    # open -> resolved is allowed, but resolved -> mitigated is NOT
    client.post(f"/incidents/{incident['id']}/events", json={"note": "closing", "new_status": "resolved"})
    resp = client.post(
        f"/incidents/{incident['id']}/events", json={"note": "bad", "new_status": "mitigated"}
    )
    assert resp.status_code == 409


def test_resolving_sets_resolved_at_and_mttr(client):
    incident = client.post(
        "/incidents", json={"service": "svc-d", "severity": "SEV1", "description": "test mttr"}
    ).json()
    assert incident["mttr_seconds"] is None

    client.post(f"/incidents/{incident['id']}/events", json={"note": "fixed", "new_status": "resolved"})

    resolved = client.get(f"/incidents/{incident['id']}").json()
    assert resolved["resolved_at"] is not None
    assert resolved["mttr_seconds"] >= 0


def test_recovery_action_recorded(client):
    incident = client.post(
        "/incidents", json={"service": "svc-e", "severity": "SEV2", "description": "test recovery"}
    ).json()

    resp = client.post(
        f"/incidents/{incident['id']}/recovery",
        json={"action": "restarted service", "outcome": "success", "performed_by": "on-call"},
    )
    assert resp.status_code == 201

    detail = client.get(f"/incidents/{incident['id']}").json()
    assert len(detail["recovery_actions"]) == 1
    assert detail["recovery_actions"][0]["outcome"] == "success"


def test_patch_incident_sets_owner_and_root_cause(client):
    incident = client.post(
        "/incidents", json={"service": "svc-f", "severity": "SEV3", "description": "test patch"}
    ).json()

    resp = client.patch(
        f"/incidents/{incident['id']}", json={"owner": "priya", "root_cause": "bad deploy"}
    )
    assert resp.status_code == 200
    assert resp.json()["owner"] == "priya"
    assert resp.json()["root_cause"] == "bad deploy"


def test_transition_to_same_status_is_noop(client):
    incident = client.post(
        "/incidents", json={"service": "svc-g", "severity": "SEV3", "description": "test noop"}
    ).json()

    resp = client.post(
        f"/incidents/{incident['id']}/events", json={"note": "still open", "new_status": "open"}
    )
    assert resp.status_code == 201
    unchanged = client.get(f"/incidents/{incident['id']}").json()
    assert unchanged["status"] == "open"


def test_reopening_resolved_incident_clears_resolved_at(client):
    incident = client.post(
        "/incidents", json={"service": "svc-h", "severity": "SEV2", "description": "test reopen"}
    ).json()
    client.post(f"/incidents/{incident['id']}/events", json={"note": "closing", "new_status": "resolved"})
    resolved = client.get(f"/incidents/{incident['id']}").json()
    assert resolved["resolved_at"] is not None

    client.post(
        f"/incidents/{incident['id']}/events",
        json={"note": "regression found, reopening", "new_status": "investigating"},
    )
    reopened = client.get(f"/incidents/{incident['id']}").json()
    assert reopened["status"] == "investigating"
    assert reopened["resolved_at"] is None


# --- Chaos -> Incident auto-integration ------------------------------------

def test_db_unavailable_chaos_opens_and_resolves_incident(client):
    # NOTE: while db-unavailable chaos is active, EVERY DB-backed endpoint
    # returns 503 -- including GET /incidents itself. So we can't verify
    # via the HTTP API while the chaos mode is still on; we check the DB
    # directly instead, the same way the auto-trigger code in chaos.py
    # does. This is a genuine gotcha the test caught: the assertion tool
    # is affected by the very failure it's trying to observe.
    from app.db.database import SessionLocal
    from app.db.models import Incident, IncidentStatus

    client.post("/chaos/db-unavailable", json={"enable": True})

    db = SessionLocal()
    try:
        open_incidents = (
            db.query(Incident)
            .filter(Incident.service == "opsguardian-api", Incident.status != IncidentStatus.RESOLVED)
            .all()
        )
        assert any("Database unavailable" in i.description for i in open_incidents)
    finally:
        db.close()

    client.post("/chaos/db-unavailable", json={"enable": False})

    # Now that the outage is cleared, the HTTP API works again.
    resolved = client.get(
        "/incidents", params={"status": "resolved", "service": "opsguardian-api"}
    ).json()
    assert any("Database unavailable" in i["description"] for i in resolved)


def test_repeated_chaos_trigger_does_not_duplicate_incidents(client):
    client.post("/chaos/error-storm", json={"rate": 0.5})
    client.post("/chaos/error-storm", json={"rate": 0.6})  # still > 0, same failure

    matching = [
        i
        for i in client.get("/incidents", params={"service": "opsguardian-api"}).json()
        if "Elevated 500 error rate" in i["description"] and i["status"] != "resolved"
    ]
    assert len(matching) == 1  # not 2 -- open_incident_if_not_exists did its job

    client.post("/chaos/error-storm", json={"rate": 0})
