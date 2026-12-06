"""Which emails each account flow sends, and the resend cooldown (real database)."""

from collections.abc import Iterator
from datetime import timedelta

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.api.deps import get_limiter
from app.core.cookies import REFRESH_COOKIE
from app.core.rate_limit import MemoryRateLimiter
from app.services import auth as auth_service
from tests.db.conftest import PASSWORD, CapturingMailer, login
from tests.db.test_auth_api import A, _email, _register, _verified_account

NEW_PASSWORD = "brand-new-pass-77"


@pytest.fixture
def cleanup(engine: Engine) -> Iterator[list[str]]:
    emails: list[str] = []
    yield emails
    with engine.begin() as c:
        c.execute(text("delete from public.users where email = any(:e)"), {"e": emails})


def _subjects(mailer: CapturingMailer, to: str) -> list[str]:
    return [subject for t, subject, _ in mailer.sent if t == to]


def test_signup_and_resend_use_their_own_templates(
    api: TestClient, mailer: CapturingMailer, cleanup: list[str]
) -> None:
    email = _email(cleanup)
    _register(api, email, name='<img src=x onerror="alert(1)">')
    assert api.post(f"{A}/resend-verification", json={"email": email}).status_code == 202
    subjects = _subjects(mailer, email)
    assert subjects[-2:] == [
        "[Caption Access] 이메일 주소를 인증해 주세요",
        "[Caption Access] 인증 메일을 다시 보내 드려요",
    ]
    html = mailer.html[-1] or ""
    assert '<html lang="ko"' in html and "이메일 인증하기" in html
    assert "/auth/verify-email#token=" in html and "localhost:3000" in html  # dev base URL from settings
    assert "<img" not in html  # user-controlled text never reaches the template


def test_password_reset_and_change_send_notices(api: TestClient, mailer: CapturingMailer, cleanup: list[str]) -> None:
    email = _verified_account(api, mailer, cleanup)
    assert api.post(f"{A}/forgot-password", json={"email": email}).status_code == 202
    token = mailer.last_token(email)
    assert api.post(f"{A}/reset-password", json={"token": token, "password": NEW_PASSWORD}).status_code == 204
    assert _subjects(mailer, email)[-2:] == [
        "[Caption Access] 비밀번호 재설정 안내",
        "[Caption Access] 비밀번호가 변경되었어요",
    ]
    # The link is single-use.
    assert api.post(f"{A}/reset-password", json={"token": token, "password": PASSWORD}).status_code == 400

    csrf = login(api, email, NEW_PASSWORD)
    res = api.post(
        f"{A}/change-password", json={"current_password": NEW_PASSWORD, "new_password": PASSWORD}, headers=csrf
    )
    assert res.status_code == 204
    assert _subjects(mailer, email)[-1] == "[Caption Access] 비밀번호가 변경되었어요"


def test_account_deletion_sends_farewell(api: TestClient, mailer: CapturingMailer, cleanup: list[str]) -> None:
    email = _verified_account(api, mailer, cleanup)
    csrf = login(api, email)
    res = api.request("DELETE", "/api/v1/me", json={"confirm_email": email, "password": PASSWORD}, headers=csrf)
    assert res.status_code == 204
    assert _subjects(mailer, email)[-1] == "[Caption Access] 회원 탈퇴가 완료되었어요"


def test_refresh_token_reuse_sends_security_alert(
    api: TestClient,
    mailer: CapturingMailer,
    cleanup: list[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    email = _verified_account(api, mailer, cleanup)
    login(api, email)
    stolen = api.cookies.get(REFRESH_COOKIE, path="/api/v1/auth")
    assert api.post(f"{A}/refresh").status_code == 200
    monkeypatch.setattr(auth_service, "ROTATION_GRACE", timedelta(seconds=-1))
    thief = TestClient(api.app, raise_server_exceptions=False)
    thief.cookies.set(REFRESH_COOKIE, stolen, path="/api/v1/auth")
    assert thief.post(f"{A}/refresh").status_code == 401
    assert _subjects(mailer, email)[-1] == "[Caption Access] 보안 알림: 로그인 세션을 해제했어요"


def test_english_profile_gets_english_email(
    api: TestClient,
    mailer: CapturingMailer,
    cleanup: list[str],
) -> None:
    email = _verified_account(api, mailer, cleanup)
    csrf = login(api, email)
    assert api.patch("/api/v1/me", json={"locale": "en"}, headers=csrf).status_code == 200
    assert api.post(f"{A}/forgot-password", json={"email": email}).status_code == 202
    assert _subjects(mailer, email)[-1] == "[Caption Access] Reset your password"
    assert '<html lang="en"' in (mailer.html[-1] or "")


def test_resend_cooldown_is_one_minute(app: FastAPI, api: TestClient, cleanup: list[str]) -> None:
    limiter = MemoryRateLimiter()  # the real limits, cooldown included
    app.dependency_overrides[get_limiter] = lambda: limiter
    email = _email(cleanup)
    _register(api, email)
    res = api.post(f"{A}/resend-verification", json={"email": email})
    assert res.status_code == 429
    assert res.json()["error"]["details"][0]["retry_after"] >= 1
    # Unknown addresses get the same answer (no account enumeration through the cooldown).
    other = _email(cleanup)
    assert api.post(f"{A}/resend-verification", json={"email": other}).status_code == 202
    assert api.post(f"{A}/resend-verification", json={"email": other}).status_code == 429
