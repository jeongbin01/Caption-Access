"""STEP 08: every state-changing route is protected against cross-site requests.

The route list comes from the app itself, so a new POST/PUT/PATCH/DELETE route is covered
automatically. With a cookie session:
- no CSRF header, or the token of another session -> 403 csrf_failed, nothing changes
- the auth routes that run before a session exists (login, register, refresh, ...) are
  guarded by the Origin check instead: a foreign or "null" Origin -> 403 forbidden_origin
"""

import uuid

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from tests.db.conftest import PASSWORD, login

PRE_SESSION = {
    "/api/v1/auth/register",
    "/api/v1/auth/verify-email",
    "/api/v1/auth/resend-verification",
    "/api/v1/auth/login",
    "/api/v1/auth/refresh",
    "/api/v1/auth/logout",
    "/api/v1/auth/forgot-password",
    "/api/v1/auth/reset-password",
}


def _unsafe_routes(app: FastAPI) -> list[tuple[str, str]]:
    out = []
    for path, ops in app.openapi()["paths"].items():
        for method in ops:
            if path.startswith("/api/") and method.upper() in ("POST", "PUT", "PATCH", "DELETE"):
                out.append((method.upper(), path))
    return out


def _fill(path: str) -> str:
    return (
        path.replace("{project_id}", str(uuid.uuid4()))
        .replace("{track_id}", str(uuid.uuid4()))
        .replace("{media_id}", str(uuid.uuid4()))
        .replace("{job_id}", str(uuid.uuid4()))
        .replace("{local_id}", "style-x")
    )


def test_every_unsafe_route_needs_the_csrf_token(app: FastAPI, api: TestClient, make_user, engine: Engine) -> None:  # noqa: ANN001
    routes = _unsafe_routes(app)
    assert len(routes) >= 28  # sanity: the sweep sees the whole API
    uid, email = make_user("CSRF")
    good = login(api, email)  # cookie session in this client
    with TestClient(app) as other_client:
        other_uid, other_email = make_user("다른 세션")
        stolen = login(other_client, other_email)  # a valid token, but of another session
    with engine.connect() as c:
        sessions_before = c.execute(
            text("select count(*) from public.auth_sessions where user_id = :u"), {"u": uid}
        ).scalar()

    protected = [(m, p) for m, p in routes if p not in PRE_SESSION]
    failures = []
    for method, path in protected:
        url = _fill(path)
        for label, headers in (("none", {}), ("other session", stolen), ("garbage", {"X-CSRF-Token": "x" * 43})):
            res = api.request(method, url, json={}, headers=headers)
            if res.status_code != 403 or res.json()["error"]["code"] != "csrf_failed":
                failures.append((method, path, label, res.status_code, res.text[:80]))
    assert failures == []
    # Nothing above changed the account: the session is alive and the real token still works.
    assert api.get("/api/v1/me").status_code == 200
    ok = api.post("/api/v1/projects", json={"title": "정상 요청"}, headers=good)
    assert ok.status_code == 201
    with engine.connect() as c:
        assert (
            c.execute(text("select count(*) from public.auth_sessions where user_id = :u"), {"u": uid}).scalar()
            == sessions_before
        )
        assert c.execute(text("select count(*) from public.projects where owner_id = :u"), {"u": uid}).scalar() == 1
    assert other_uid != uid


def test_pre_session_routes_refuse_foreign_origins(app: FastAPI, api: TestClient, make_user) -> None:  # noqa: ANN001
    _uid, email = make_user("Origin")
    for origin in ("https://evil.example", "null", "http://localhost:3000.evil.example"):
        for method, path in _unsafe_routes(app):
            res = api.request(
                method, _fill(path), json={"email": email, "password": PASSWORD}, headers={"Origin": origin}
            )
            assert res.status_code == 403, (origin, method, path, res.status_code)
            assert res.json()["error"]["code"] == "forbidden_origin"
    # The allowed origin still signs in.
    res = api.post(
        "/api/v1/auth/login", json={"email": email, "password": PASSWORD}, headers={"Origin": "http://localhost:3000"}
    )
    assert res.status_code == 200
