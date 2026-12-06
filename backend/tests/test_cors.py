from fastapi.testclient import TestClient

PREFLIGHT = {"Access-Control-Request-Method": "PATCH", "Access-Control-Request-Headers": "authorization,content-type"}


def test_allowed_origin_preflight(client: TestClient) -> None:
    res = client.options("/api/v1/health", headers={"Origin": "http://localhost:3000", **PREFLIGHT})
    assert res.status_code == 200
    assert res.headers["access-control-allow-origin"] == "http://localhost:3000"
    assert res.headers["access-control-allow-credentials"] == "true"


def test_disallowed_origin_gets_no_cors_headers(client: TestClient) -> None:
    res = client.options("/api/v1/health", headers={"Origin": "https://evil.example", **PREFLIGHT})
    assert res.status_code == 400
    assert "access-control-allow-origin" not in res.headers

    simple = client.get("/api/v1/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in simple.headers


def test_request_id_is_exposed_to_browser(client: TestClient) -> None:
    res = client.get("/api/v1/health", headers={"Origin": "http://localhost:3000"})
    assert "x-request-id" in res.headers["access-control-expose-headers"].lower()


def test_error_responses_carry_cors_headers(client: TestClient) -> None:
    res = client.get("/__test__/boom", headers={"Origin": "http://localhost:3000"})
    assert res.status_code == 500
    assert res.headers["access-control-allow-origin"] == "http://localhost:3000"
