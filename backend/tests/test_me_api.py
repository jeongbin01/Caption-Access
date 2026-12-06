"""Authentication on protected routes without a database: tokens, cookies, CSRF, Origin."""

import uuid
from collections.abc import Iterator

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.core.cookies import ACCESS_COOKIE, csrf_token_for
from app.db.session import get_db
from app.services import auth as auth_service
from tests.auth_helpers import TEST_JWT_SECRET, bearer, claims, sign
from tests.conftest import build_app


@pytest.fixture
def auth_app(monkeypatch: pytest.MonkeyPatch) -> FastAPI:
    app = build_app(jwt_secret_key=TEST_JWT_SECRET)
    app.dependency_overrides[get_db] = lambda: iter([object()])
    monkeypatch.setattr(auth_service, "session_is_active", lambda db, uid, sid: True)
    return app


@pytest.fixture
def api(auth_app: FastAPI) -> Iterator[TestClient]:
    with TestClient(auth_app, raise_server_exceptions=False) as c:
        yield c


def test_not_configured_is_503(client: TestClient) -> None:
    res = client.get("/api/v1/me", headers=bearer("x"))
    assert res.status_code == 503
    assert res.json()["error"]["code"] == "auth_not_configured"


def test_missing_token_is_401(api: TestClient) -> None:
    res = api.get("/api/v1/me")
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "unauthorized"


def test_invalid_and_expired_tokens(api: TestClient) -> None:
    assert api.get("/api/v1/me", headers=bearer("garbage")).json()["error"]["code"] == "invalid_token"
    res = api.get("/api/v1/me", headers=bearer(sign(claims(iat=1, exp=2))))
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "token_expired"


def test_revoked_session_is_401(api: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(auth_service, "session_is_active", lambda db, uid, sid: False)
    res = api.get("/api/v1/me", headers=bearer(sign(claims())))
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "session_revoked"


def test_user_id_in_body_is_ignored(api: TestClient) -> None:
    """PATCH /me accepts no id field: identity only comes from the verified token."""
    res = api.patch("/api/v1/me", headers=bearer(sign(claims())), json={"id": str(uuid.uuid4()), "display_name": "x"})
    assert res.status_code == 422


def test_cookie_auth_needs_csrf_header_for_writes(api: TestClient) -> None:
    sid = uuid.uuid4()
    api.cookies.set(ACCESS_COOKIE, sign(claims(session_id=sid)))
    res = api.patch("/api/v1/me", json={"display_name": "x"})
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "csrf_failed"
    res = api.patch("/api/v1/me", json={"display_name": "x"}, headers={"X-CSRF-Token": "wrong"})
    assert res.json()["error"]["code"] == "csrf_failed"
    # Token from another session doesn't work either.
    other = csrf_token_for(api.app.state.settings, uuid.uuid4())  # type: ignore[attr-defined]
    assert api.patch("/api/v1/me", json={"display_name": "x"}, headers={"X-CSRF-Token": other}).status_code == 403


def test_bearer_auth_needs_no_csrf(api: TestClient) -> None:
    res = api.post("/api/v1/auth/change-password", headers=bearer(sign(claims())), json={"current_password": "x"})
    assert res.status_code == 422  # reached validation, not blocked by CSRF


def test_foreign_origin_is_rejected_for_writes(api: TestClient) -> None:
    res = api.post("/api/v1/auth/login", headers={"Origin": "https://evil.example"}, json={})
    assert res.status_code == 403
    assert res.json()["error"]["code"] == "forbidden_origin"
    assert api.post("/api/v1/auth/login", headers={"Origin": "null"}, json={}).status_code == 403
    # Allowed frontend origin passes through to validation.
    assert api.post("/api/v1/auth/login", headers={"Origin": "http://localhost:3000"}, json={}).status_code == 422


def test_delete_requires_password_field(api: TestClient) -> None:
    res = api.request("DELETE", "/api/v1/me", headers=bearer(sign(claims())), json={"confirm_email": "a@b.co"})
    assert res.status_code == 422


def test_auth_routes_are_503_when_not_configured(client: TestClient) -> None:
    res = client.post("/api/v1/auth/login", json={"email": "a@example.com", "password": "x"})
    assert res.status_code == 503


def test_openapi_documents_auth(api: TestClient) -> None:
    spec = api.get("/api/v1/openapi.json").json()
    assert {"HTTPBearer", "APIKeyCookie"} <= set(spec["components"]["securitySchemes"])
    for path in ["register", "login", "logout", "refresh", "verify-email", "resend-verification",
                 "forgot-password", "reset-password", "change-password", "session"]:  # fmt: skip
        assert f"/api/v1/auth/{path}" in spec["paths"], path
    assert {"get", "patch", "delete"} <= set(spec["paths"]["/api/v1/me"])
