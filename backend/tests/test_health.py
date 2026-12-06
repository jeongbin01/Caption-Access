from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.api.v1.health import get_dependency_checks


def test_liveness(client: TestClient) -> None:
    res = client.get("/api/v1/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["environment"] == "test"


def test_readiness_ok_when_all_checks_pass(app: FastAPI, client: TestClient) -> None:
    app.dependency_overrides[get_dependency_checks] = lambda: {"database": lambda: None, "redis": lambda: None}
    res = client.get("/api/v1/health/ready")
    assert res.status_code == 200
    assert res.json() == {
        "status": "ok",
        "checks": {"database": {"status": "ok", "message": None}, "redis": {"status": "ok", "message": None}},
    }


def test_readiness_503_and_no_internal_detail_on_failure(app: FastAPI, client: TestClient) -> None:
    def broken() -> None:
        raise ConnectionError("password=hunter2 host=db")

    app.dependency_overrides[get_dependency_checks] = lambda: {"database": broken, "redis": lambda: None}
    res = client.get("/api/v1/health/ready")
    assert res.status_code == 503
    body = res.json()
    assert body["status"] == "error"
    assert body["checks"]["database"]["status"] == "error"
    assert body["checks"]["redis"]["status"] == "ok"
    assert "hunter2" not in res.text
