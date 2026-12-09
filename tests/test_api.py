"""
Phase 2 smoke tests -- proves the wiring works end to end.
Phase 9 will expand this into the full test suite (failure injection,
80%+ coverage target, etc). Uses the default SQLite dev DB.
"""
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.db.database import Base, engine
from app.db import models  # noqa: F401  (registers models on Base.metadata)


@pytest.fixture(scope="module")
def client():
    # Tests create the schema directly via create_all() instead of running
    # Alembic migrations -- this is a deliberate, common trade-off: it's
    # fast and gives every test run a guaranteed-clean schema. It does NOT
    # replace migration testing; a real CI pipeline should also run
    # `alembic upgrade head` against a throwaway Postgres to catch
    # migration-specific bugs (e.g. a migration that doesn't match the
    # current models).
    Base.metadata.create_all(bind=engine)
    with TestClient(app) as c:
        yield c
    Base.metadata.drop_all(bind=engine)


def test_liveness(client):
    resp = client.get("/health/live")
    assert resp.status_code == 200
    assert resp.json()["status"] == "alive"


def test_readiness(client):
    resp = client.get("/health/ready")
    assert resp.status_code == 200
    assert resp.json()["database"] == "reachable"


def test_metrics_endpoint_exposes_prometheus_format(client):
    resp = client.get("/metrics")
    assert resp.status_code == 200
    assert b"http_requests_total" in resp.content


def test_create_and_fetch_order(client):
    create_resp = client.post("/orders")
    assert create_resp.status_code == 201
    order = create_resp.json()
    assert order["status"] == "pending"

    get_resp = client.get(f"/orders/{order['id']}")
    assert get_resp.status_code == 200
    assert get_resp.json()["id"] == order["id"]


def test_get_nonexistent_order_returns_404(client):
    resp = client.get("/orders/does-not-exist")
    assert resp.status_code == 404


def test_payment_success_updates_order_status(client):
    order = client.post("/orders").json()
    pay_resp = client.post(f"/payments/{order['id']}")
    assert pay_resp.status_code == 200
    assert pay_resp.json()["status"] == "paid"


def test_payment_on_already_paid_order_conflicts(client):
    order = client.post("/orders").json()
    client.post(f"/payments/{order['id']}")
    second_attempt = client.post(f"/payments/{order['id']}")
    assert second_attempt.status_code == 409


def test_inventory_known_sku(client):
    resp = client.get("/inventory/sku-widget-1")
    assert resp.status_code == 200
    assert resp.json()["in_stock"] is True


def test_inventory_unknown_sku_404(client):
    resp = client.get("/inventory/does-not-exist")
    assert resp.status_code == 404


def test_request_id_header_present(client):
    resp = client.get("/health/live")
    assert "X-Request-ID" in resp.headers


def test_list_orders_returns_created_orders(client):
    client.post("/orders")
    resp = client.get("/orders")
    assert resp.status_code == 200
    assert isinstance(resp.json(), list)
    assert len(resp.json()) >= 1


def test_ship_nonexistent_order_404(client):
    resp = client.post("/orders/does-not-exist/ship")
    assert resp.status_code == 404


def test_payment_on_nonexistent_order_404(client):
    resp = client.post("/payments/does-not-exist")
    assert resp.status_code == 404


def test_payment_failure_path(client, monkeypatch):
    # Force the failure branch deterministically instead of relying on
    # random.random() -- a flaky test that only sometimes exercises this
    # path would be worse than no test at all.
    import app.routers.payments as payments_module
    monkeypatch.setattr(payments_module.settings, "payment_failure_rate", 1.0)

    order = client.post("/orders").json()
    resp = client.post(f"/payments/{order['id']}")

    assert resp.status_code == 402
    failed_order = client.get(f"/orders/{order['id']}").json()
    assert failed_order["status"] == "failed"


def test_readiness_reports_not_ready_on_db_error(client):
    from app.main import app as fastapi_app
    from app.db.database import get_db

    class _BrokenSession:
        def execute(self, *args, **kwargs):
            raise RuntimeError("simulated query failure")

    def _broken_get_db():
        yield _BrokenSession()

    fastapi_app.dependency_overrides[get_db] = _broken_get_db
    try:
        resp = client.get("/health/ready")
        assert resp.status_code == 503
        assert resp.json()["database"] == "unreachable"
    finally:
        fastapi_app.dependency_overrides.pop(get_db, None)
