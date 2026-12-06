"""Self-hosted auth against the real database: the whole account lifecycle and its attack cases."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.core.config import Settings
from app.core.cookies import ACCESS_COOKIE, REFRESH_COOKIE
from app.services import auth as auth_service
from tests.db.conftest import PASSWORD, CapturingMailer, login

A = "/api/v1/auth"
NEW_PASSWORD = "brand-new-pass-99"


@pytest.fixture
def cleanup(engine: Engine) -> Iterator[list[str]]:
    emails: list[str] = []
    yield emails
    with engine.begin() as c:
        c.execute(text("delete from public.users where email = any(:e)"), {"e": emails})


def _email(cleanup: list[str]) -> str:
    email = f"{uuid.uuid4().hex[:10]}@example.com"
    cleanup.append(email)
    return email


def _register(api: TestClient, email: str, password: str = PASSWORD, name: str = "새 사용자") -> None:
    s = Settings()
    res = api.post(
        f"{A}/register",
        json={
            "email": email,
            "password": password,
            "display_name": name,
            "terms_version": s.terms_version,
            "privacy_version": s.privacy_version,
        },
    )
    assert res.status_code == 202, res.text
    assert res.json() == {"status": "accepted"}


def _verified_account(api: TestClient, mailer: CapturingMailer, cleanup: list[str]) -> str:
    email = _email(cleanup)
    _register(api, email)
    assert api.post(f"{A}/verify-email", json={"token": mailer.last_token(email)}).status_code == 204
    return email


def test_full_lifecycle(api: TestClient, mailer: CapturingMailer, cleanup: list[str], engine: Engine) -> None:
    email = _email(cleanup)
    _register(api, email.upper())  # normalized to lower case

    # Not verified yet: correct password still can't sign in.
    res = api.post(f"{A}/login", json={"email": email, "password": PASSWORD})
    assert res.status_code == 403 and res.json()["error"]["code"] == "email_not_verified"

    token = mailer.last_token(email)
    assert "/auth/verify-email#token=" in mailer.sent[-1][2]
    assert api.post(f"{A}/verify-email", json={"token": token}).status_code == 204
    assert api.post(f"{A}/verify-email", json={"token": token}).status_code == 400  # one-time

    res = api.post(f"{A}/login", json={"email": email, "password": PASSWORD})
    assert res.status_code == 200
    body = res.json()
    assert body["user"]["email"] == email and body["user"]["display_name"] == "새 사용자"
    assert "access_token" not in res.text and "refresh_token" not in res.text
    set_cookie = res.headers.get_list("set-cookie")
    assert any(c.startswith(f"{ACCESS_COOKIE}=") and "HttpOnly" in c and "SameSite=lax" in c for c in set_cookie)
    assert any(c.startswith(f"{REFRESH_COOKIE}=") and "Path=/api/v1/auth" in c for c in set_cookie)
    csrf = {"X-CSRF-Token": body["csrf_token"]}

    me = api.get("/api/v1/me").json()
    assert me["email"] == email and me["email_verified"] is True and me["pending_consents"] == []
    assert api.get(f"{A}/session").json()["csrf_token"] == body["csrf_token"]

    assert api.patch("/api/v1/me", json={"display_name": "바뀐 이름"}).status_code == 403  # no CSRF header
    assert api.patch("/api/v1/me", json={"display_name": "바뀐 이름"}, headers=csrf).status_code == 200

    # Password hash in the database is Argon2id, never the password.
    with engine.connect() as c:
        stored = c.execute(text("select password_hash from public.users where email = :e"), {"e": email}).scalar()
    assert stored.startswith("$argon2id$") and PASSWORD not in stored

    assert api.post(f"{A}/logout").status_code == 204
    assert api.get("/api/v1/me").status_code == 401


def test_refresh_rotation_and_reuse_detection(
    api: TestClient, mailer: CapturingMailer, cleanup: list[str], engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    email = _verified_account(api, mailer, cleanup)
    login(api, email)
    first = api.cookies.get(REFRESH_COOKIE, path="/api/v1/auth")
    res = api.post(f"{A}/refresh")
    assert res.status_code == 200
    second = api.cookies.get(REFRESH_COOKIE, path="/api/v1/auth")
    assert second and second != first
    assert api.get("/api/v1/me").status_code == 200

    # Within the grace window an old token is only "superseded" (another tab refreshed).
    thief = TestClient(api.app, raise_server_exceptions=False)
    thief.cookies.set(REFRESH_COOKIE, first, path="/api/v1/auth")
    assert thief.post(f"{A}/refresh").json()["error"]["code"] == "refresh_superseded"

    # After it, presenting the rotated token again revokes the whole session family.
    monkeypatch.setattr(auth_service, "ROTATION_GRACE", timedelta(seconds=-1))
    res = thief.post(f"{A}/refresh")
    assert res.status_code == 401 and res.json()["error"]["code"] == "invalid_token"
    assert api.get("/api/v1/me").status_code == 401  # the legitimate session is gone too
    assert api.post(f"{A}/refresh").status_code == 401
    with engine.connect() as c:
        reasons = set(
            c.execute(
                text(
                    "select s.revoked_reason from public.auth_sessions s join public.users u on u.id = s.user_id "
                    "where u.email = :e"
                ),
                {"e": email},
            ).scalars()
        )
    assert "reuse_detected" in reasons


def test_refresh_without_cookie_or_with_garbage(api: TestClient) -> None:
    assert api.post(f"{A}/refresh").status_code == 401
    api.cookies.set(REFRESH_COOKIE, "x" * 43, path="/api/v1/auth")
    assert api.post(f"{A}/refresh").status_code == 401


def test_login_does_not_reveal_accounts(api: TestClient, mailer: CapturingMailer, cleanup: list[str]) -> None:
    email = _verified_account(api, mailer, cleanup)
    wrong = api.post(f"{A}/login", json={"email": email, "password": "wrong-pass-1"})
    unknown = api.post(f"{A}/login", json={"email": "nobody-" + email, "password": "wrong-pass-1"})
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["code"] == unknown.json()["error"]["code"] == "invalid_credentials"
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]


def test_register_existing_email_is_indistinguishable(
    api: TestClient, mailer: CapturingMailer, cleanup: list[str], engine: Engine
) -> None:
    email = _verified_account(api, mailer, cleanup)
    _register(api, email, password="other-pass-1")
    assert mailer.sent[-1][0] == email and "이미 가입된" in mailer.sent[-1][2]
    # The existing account and its password are untouched.
    login(api, email)
    with engine.connect() as c:
        assert c.execute(text("select count(*) from public.users where email = :e"), {"e": email}).scalar() == 1


def test_register_rejects_outdated_terms_and_weak_password(api: TestClient, cleanup: list[str]) -> None:
    email = _email(cleanup)
    base = {"email": email, "password": PASSWORD, "display_name": "x", "privacy_version": Settings().privacy_version}
    assert api.post(f"{A}/register", json={**base, "terms_version": "2000-01-01"}).status_code == 409
    weak = {**base, "terms_version": Settings().terms_version, "password": "onlyletters"}
    assert api.post(f"{A}/register", json=weak).status_code == 422


def test_forgot_and_reset_password(api: TestClient, mailer: CapturingMailer, cleanup: list[str]) -> None:
    email = _verified_account(api, mailer, cleanup)
    other_browser = TestClient(api.app, raise_server_exceptions=False)
    login(other_browser, email)

    before = len(mailer.sent)
    assert api.post(f"{A}/forgot-password", json={"email": "nobody-" + email}).status_code == 202
    assert len(mailer.sent) == before  # no mail, same answer
    assert api.post(f"{A}/forgot-password", json={"email": email}).status_code == 202
    token = mailer.last_token(email)
    assert "/reset-password/update#token=" in mailer.sent[-1][2]

    assert api.post(f"{A}/reset-password", json={"token": token, "password": NEW_PASSWORD}).status_code == 204
    assert api.post(f"{A}/reset-password", json={"token": token, "password": NEW_PASSWORD}).status_code == 400
    assert other_browser.get("/api/v1/me").status_code == 401  # every session signed out
    assert api.post(f"{A}/login", json={"email": email, "password": PASSWORD}).status_code == 401
    login(api, email, NEW_PASSWORD)


def test_newer_reset_link_invalidates_older(api: TestClient, mailer: CapturingMailer, cleanup: list[str]) -> None:
    email = _verified_account(api, mailer, cleanup)
    api.post(f"{A}/forgot-password", json={"email": email})
    old = mailer.last_token(email)
    api.post(f"{A}/forgot-password", json={"email": email})
    assert api.post(f"{A}/reset-password", json={"token": old, "password": NEW_PASSWORD}).status_code == 400
    new = mailer.last_token(email)
    assert api.post(f"{A}/reset-password", json={"token": new, "password": NEW_PASSWORD}).status_code == 204


def test_expired_reset_link(api: TestClient, mailer: CapturingMailer, cleanup: list[str], engine: Engine) -> None:
    email = _verified_account(api, mailer, cleanup)
    api.post(f"{A}/forgot-password", json={"email": email})
    token = mailer.last_token(email)
    with engine.begin() as c:
        c.execute(
            text(
                "update public.auth_tokens set created_at = :t, expires_at = :t + interval '1 second' "
                "where purpose = 'reset_password' and used_at is null"
            ),  # fmt: skip
            {"t": datetime.now(UTC) - timedelta(days=1)},
        )
    assert api.post(f"{A}/reset-password", json={"token": token, "password": NEW_PASSWORD}).status_code == 400


def test_change_password_keeps_this_session_only(api: TestClient, mailer: CapturingMailer, cleanup: list[str]) -> None:
    email = _verified_account(api, mailer, cleanup)
    csrf = login(api, email)
    other_browser = TestClient(api.app, raise_server_exceptions=False)
    login(other_browser, email)

    bad = {"current_password": "wrong-pass-1", "new_password": NEW_PASSWORD}
    assert api.post(f"{A}/change-password", json=bad, headers=csrf).status_code == 400
    good = {"current_password": PASSWORD, "new_password": NEW_PASSWORD}
    assert api.post(f"{A}/change-password", json=good).status_code == 403  # CSRF required
    assert api.post(f"{A}/change-password", json=good, headers=csrf).status_code == 204
    assert api.get("/api/v1/me").status_code == 200
    assert other_browser.get("/api/v1/me").status_code == 401


def test_resend_verification(api: TestClient, mailer: CapturingMailer, cleanup: list[str]) -> None:
    email = _email(cleanup)
    _register(api, email)
    first = mailer.last_token(email)
    assert api.post(f"{A}/resend-verification", json={"email": email}).status_code == 202
    second = mailer.last_token(email)
    assert first != second
    assert api.post(f"{A}/verify-email", json={"token": first}).status_code == 400
    assert api.post(f"{A}/verify-email", json={"token": second}).status_code == 204
    assert api.post(f"{A}/resend-verification", json={"email": "nobody-" + email}).status_code == 202


def test_login_rate_limit(api: TestClient, mailer: CapturingMailer, cleanup: list[str]) -> None:
    email = _verified_account(api, mailer, cleanup)
    codes = [api.post(f"{A}/login", json={"email": email, "password": "wrong-pass-1"}).status_code for _ in range(11)]
    assert codes[:10] == [401] * 10
    assert codes[10] == 429
    # Even the right password is refused while limited.
    assert api.post(f"{A}/login", json={"email": email, "password": PASSWORD}).status_code == 429


def test_delete_account(api: TestClient, mailer: CapturingMailer, cleanup: list[str], engine: Engine) -> None:
    email = _verified_account(api, mailer, cleanup)
    csrf = login(api, email)
    project = api.post("/api/v1/projects", json={"title": "지울 프로젝트"}, headers=csrf)
    assert project.status_code == 201, project.text

    res = api.request("DELETE", "/api/v1/me", json={"confirm_email": email, "password": "wrong-pass-1"}, headers=csrf)
    assert res.status_code == 400
    res = api.request("DELETE", "/api/v1/me", json={"confirm_email": "x" + email, "password": PASSWORD}, headers=csrf)
    assert res.status_code == 422
    res = api.request("DELETE", "/api/v1/me", json={"confirm_email": email, "password": PASSWORD}, headers=csrf)
    assert res.status_code == 204
    with engine.connect() as c:
        assert c.execute(text("select count(*) from public.users where email = :e"), {"e": email}).scalar() == 0
        pid = project.json()["id"]
        assert c.execute(text("select count(*) from public.projects where id = :p"), {"p": pid}).scalar() == 0
    assert api.get("/api/v1/me").status_code == 401


def test_migrated_account_without_password_must_reset(
    api: TestClient, mailer: CapturingMailer, cleanup: list[str], engine: Engine
) -> None:
    """Accounts copied by migration 0003 have no password hash: login fails like a wrong password."""
    email = _email(cleanup)
    with engine.begin() as c:
        uid = c.execute(
            text("insert into public.users (email, email_verified_at) values (:e, now()) returning id"), {"e": email}
        ).scalar_one()
        c.execute(text("insert into public.profiles (id, display_name) values (:u, '이전 사용자')"), {"u": uid})
    res = api.post(f"{A}/login", json={"email": email, "password": PASSWORD})
    assert res.status_code == 401 and res.json()["error"]["code"] == "invalid_credentials"
    api.post(f"{A}/forgot-password", json={"email": email})
    token = mailer.last_token(email)
    assert api.post(f"{A}/reset-password", json={"token": token, "password": NEW_PASSWORD}).status_code == 204
    login(api, email, NEW_PASSWORD)
