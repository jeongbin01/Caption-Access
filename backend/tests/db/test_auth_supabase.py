"""Sign-up verification and password reset with AUTH_EMAIL_PROVIDER=supabase (real test database,
in-memory Supabase). Accounts, sessions and data stay in this backend; Supabase only proves the address."""

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.api.deps import get_limiter, get_mailer
from app.core.cookies import REFRESH_COOKIE
from app.core.rate_limit import MemoryRateLimiter
from app.services import supabase_auth
from tests.conftest import build_app
from tests.db.conftest import PASSWORD, TEST_JWT_SECRET, CapturingMailer, login
from tests.db.test_auth_api import A, _email, _register
from tests.fake_supabase import FAKE_KEY, FAKE_URL, FakeSupabase

NEW_PASSWORD = "brand-new-pass-55"


@pytest.fixture
def fake() -> Iterator[FakeSupabase]:
    fake = FakeSupabase()
    old = supabase_auth.client_factory.transport
    supabase_auth.client_factory.transport = fake.transport
    yield fake
    supabase_auth.client_factory.transport = old


@pytest.fixture
def app(mailer: CapturingMailer, fake: FakeSupabase) -> FastAPI:  # noqa: ARG001 - the fake must be in place
    app = build_app(
        jwt_secret_key=TEST_JWT_SECRET,
        auth_email_provider="supabase",
        supabase_url=FAKE_URL,
        supabase_publishable_key=FAKE_KEY,
    )
    limiter = MemoryRateLimiter(ignore=frozenset({"email:cooldown"}))
    app.dependency_overrides[get_mailer] = lambda: mailer
    app.dependency_overrides[get_limiter] = lambda: limiter
    return app


@pytest.fixture
def cleanup(engine: Engine) -> Iterator[list[str]]:
    emails: list[str] = []
    yield emails
    with engine.begin() as c:
        c.execute(text("delete from public.users where email = any(:e)"), {"e": emails})


def _link(fake: FakeSupabase, email: str, **open_kw: object) -> str:
    """What the page posts after Supabase redirected it: `<rid>.<code>`."""
    mail = fake.last_email(email)
    return f"{mail.rid}.{fake.open_link(mail, **open_kw)}"  # type: ignore[arg-type]


def _verified(api: TestClient, fake: FakeSupabase, cleanup: list[str]) -> str:
    email = _email(cleanup)
    _register(api, email)
    assert api.post(f"{A}/verify-email", json={"token": _link(fake, email)}).status_code == 204
    return email


def test_signup_verification_through_supabase(
    api: TestClient, fake: FakeSupabase, mailer: CapturingMailer, cleanup: list[str]
) -> None:
    email = _email(cleanup)
    _register(api, email)
    assert fake.last_email(email).flow == "email/signup"
    assert not mailer.sent  # no own verification email
    assert api.post(f"{A}/login", json={"email": email, "password": PASSWORD}).status_code == 403
    token = _link(fake, email)
    assert api.post(f"{A}/verify-email", json={"token": token}).status_code == 204
    login(api, email)  # the local password, never given to Supabase
    assert api.post(f"{A}/verify-email", json={"token": token}).status_code == 400  # single use
    assert fake.logouts == 1


def test_resend_sends_a_new_supabase_link_and_retires_the_old_one(
    api: TestClient, fake: FakeSupabase, cleanup: list[str]
) -> None:
    email = _email(cleanup)
    _register(api, email)
    first = fake.last_email(email)
    assert api.post(f"{A}/resend-verification", json={"email": email}).status_code == 202
    second = fake.last_email(email)
    assert second.rid != first.rid
    old = f"{first.rid}.{fake.open_link(first)}"
    assert api.post(f"{A}/verify-email", json={"token": old}).status_code == 400
    assert api.post(f"{A}/verify-email", json={"token": _link(fake, email)}).status_code == 204


def test_a_bare_token_or_an_access_token_is_not_enough(api: TestClient, fake: FakeSupabase, cleanup: list[str]) -> None:
    email = _email(cleanup)
    _register(api, email)
    rid = fake.last_email(email).rid
    access_like = "eyJhbGciOiJFUzI1NiJ9.eyJzdWIiOiJ4In0.sig"
    for token in (rid, f"{rid}.{access_like}"[:128], access_like):
        assert api.post(f"{A}/verify-email", json={"token": token}).status_code in (400, 422)
    assert api.post(f"{A}/login", json={"email": email, "password": PASSWORD}).status_code == 403


def test_another_users_link_cannot_verify_this_account(api: TestClient, fake: FakeSupabase, cleanup: list[str]) -> None:
    victim, attacker = _email(cleanup), _email(cleanup)
    _register(api, victim)
    _register(api, attacker)
    victim_rid = fake.last_email(victim).rid
    attacker_code = fake.open_link(fake.last_email(attacker))
    assert api.post(f"{A}/verify-email", json={"token": f"{victim_rid}.{attacker_code}"}).status_code == 400
    assert api.post(f"{A}/login", json={"email": victim, "password": PASSWORD}).status_code == 403


def test_password_reset_through_supabase_revokes_sessions_and_keeps_data(
    api: TestClient, app: FastAPI, fake: FakeSupabase, mailer: CapturingMailer, cleanup: list[str], engine: Engine
) -> None:
    email = _verified(api, fake, cleanup)
    login(api, email)
    old_refresh = api.cookies.get(REFRESH_COOKIE)
    with engine.begin() as c:
        uid = c.execute(text("select id from public.users where email = :e"), {"e": email}).scalar_one()
        c.execute(text("insert into public.projects (owner_id, title) values (:o, '보존 확인')"), {"o": uid})

    assert api.post(f"{A}/forgot-password", json={"email": email}).status_code == 202
    assert fake.last_email(email).flow == "recovery"
    token = _link(fake, email)
    assert api.post(f"{A}/reset-password", json={"token": token, "password": NEW_PASSWORD}).status_code == 204
    assert mailer.sent[-1][1] == "[Caption Access] 비밀번호가 변경되었어요"  # notice keeps MAIL_PROVIDER

    with TestClient(app, raise_server_exceptions=False) as other:  # the old session is gone
        other.cookies.set(REFRESH_COOKIE, old_refresh or "", path="/api/v1/auth")
        assert other.post(f"{A}/refresh").status_code == 401
    assert api.post(f"{A}/login", json={"email": email, "password": PASSWORD}).status_code == 401
    login(api, email, NEW_PASSWORD)
    with engine.begin() as c:
        kept = c.execute(text("select count(*) from public.projects where owner_id = :o"), {"o": uid}).scalar_one()
    assert kept == 1
    assert api.post(f"{A}/reset-password", json={"token": token, "password": PASSWORD}).status_code == 400


def test_reset_needs_a_recovery_link(api: TestClient, fake: FakeSupabase, cleanup: list[str]) -> None:
    email = _verified(api, fake, cleanup)
    api.post(f"{A}/forgot-password", json={"email": email})
    for method in ("magiclink", "password"):
        token = _link(fake, email, method=method)
        res = api.post(f"{A}/reset-password", json={"token": token, "password": NEW_PASSWORD})
        assert res.status_code == 400
    login(api, email)  # unchanged


def test_verify_link_cannot_reset_and_reset_link_cannot_verify(
    api: TestClient, fake: FakeSupabase, cleanup: list[str]
) -> None:
    email = _email(cleanup)
    _register(api, email)
    verify_token = _link(fake, email)
    res = api.post(f"{A}/reset-password", json={"token": verify_token, "password": NEW_PASSWORD})
    assert res.status_code == 400  # our token's purpose is verify_email
    assert api.post(f"{A}/verify-email", json={"token": verify_token}).status_code == 204


def test_expired_links_are_refused(api: TestClient, fake: FakeSupabase, cleanup: list[str], engine: Engine) -> None:
    email = _email(cleanup)
    _register(api, email)
    assert api.post(f"{A}/verify-email", json={"token": _link(fake, email, expired=True)}).status_code == 400
    api.post(f"{A}/resend-verification", json={"email": email})
    token = _link(fake, email)
    with engine.begin() as c:  # our own token past its lifetime
        c.execute(
            text(
                "update public.auth_tokens set created_at = now() - interval '2 days', "
                "expires_at = now() - interval '1 day' where user_id = "
                "(select id from public.users where email = :e) and used_at is null"
            ),
            {"e": email},
        )
    assert api.post(f"{A}/verify-email", json={"token": token}).status_code == 400


def test_the_same_link_used_twice_at_once_succeeds_only_once(
    app: FastAPI, api: TestClient, fake: FakeSupabase, cleanup: list[str]
) -> None:
    email = _verified(api, fake, cleanup)
    api.post(f"{A}/forgot-password", json={"email": email})
    token = _link(fake, email)

    def attempt(password: str) -> int:
        with TestClient(app, raise_server_exceptions=False) as c:
            return c.post(f"{A}/reset-password", json={"token": token, "password": password}).status_code

    with ThreadPoolExecutor(2) as pool:
        codes = sorted(pool.map(attempt, [NEW_PASSWORD, NEW_PASSWORD + "x"]))
    assert codes == [204, 400]


def test_supabase_outage_keeps_the_account_and_the_link(
    api: TestClient, fake: FakeSupabase, cleanup: list[str]
) -> None:
    email = _email(cleanup)
    fake.fail = "connect"
    _register(api, email)  # the account is created; the email just isn't sent
    fake.fail = None
    api.post(f"{A}/resend-verification", json={"email": email})
    token = _link(fake, email)
    fake.fail, fake.fail_paths = "connect", ("/token",)
    res = api.post(f"{A}/verify-email", json={"token": token})
    assert res.status_code == 503 and res.json()["error"]["code"] == "email_service_unavailable"
    fake.fail = None
    assert api.post(f"{A}/verify-email", json={"token": token}).status_code == 204


def test_supabase_rate_limit_does_not_break_the_request(
    api: TestClient, fake: FakeSupabase, cleanup: list[str]
) -> None:
    email = _verified(api, fake, cleanup)
    fake.fail = 429
    assert api.post(f"{A}/forgot-password", json={"email": email}).status_code == 202  # same answer as always
    assert fake.calls[-1] == "/signup"  # tried once, no retry loop
    fake.fail = None
    login(api, email)


def test_existing_confirmed_supabase_account_gets_a_magic_link(
    api: TestClient, fake: FakeSupabase, cleanup: list[str]
) -> None:
    email = _email(cleanup)
    fake.users[email] = {"id": "old-supabase-user", "confirmed": True}
    _register(api, email)
    assert fake.last_email(email).flow == "magiclink"
    assert api.post(f"{A}/verify-email", json={"token": _link(fake, email)}).status_code == 204


def test_reset_for_an_address_without_supabase_account_uses_the_confirmation(
    api: TestClient, fake: FakeSupabase, cleanup: list[str]
) -> None:
    email = _verified(api, fake, cleanup)
    del fake.users[email]  # e.g. an account verified before the switch
    api.post(f"{A}/forgot-password", json={"email": email})
    assert fake.last_email(email).flow == "email/signup"
    token = _link(fake, email)
    assert api.post(f"{A}/reset-password", json={"token": token, "password": NEW_PASSWORD}).status_code == 204
    login(api, email, NEW_PASSWORD)


def test_unknown_or_verified_addresses_get_the_same_answer_and_no_supabase_call(
    api: TestClient, fake: FakeSupabase, cleanup: list[str]
) -> None:
    verified = _verified(api, fake, cleanup)
    before = len(fake.calls)
    for email in ("nobody-here@example.com", verified):
        res = api.post(f"{A}/resend-verification", json={"email": email})
        assert res.status_code == 202
    res = api.post(f"{A}/forgot-password", json={"email": "nobody-here@example.com"})
    assert res.status_code == 202
    assert len(fake.calls) == before  # nothing reveals (or spends Supabase quota on) unknown addresses


def test_email_endpoints_are_rate_limited(engine: Engine, fake: FakeSupabase, cleanup: list[str]) -> None:  # noqa: ARG001
    app = build_app(
        jwt_secret_key=TEST_JWT_SECRET,
        auth_email_provider="supabase",
        supabase_url=FAKE_URL,
        supabase_publishable_key=FAKE_KEY,
    )
    app.dependency_overrides[get_mailer] = lambda: CapturingMailer()
    limiter = MemoryRateLimiter()  # real limits, cooldown included
    app.dependency_overrides[get_limiter] = lambda: limiter
    with TestClient(app, raise_server_exceptions=False) as c:
        email = _email(cleanup)
        assert c.post(f"{A}/forgot-password", json={"email": email}).status_code == 202
        res = c.post(f"{A}/forgot-password", json={"email": email})
    assert res.status_code == 429 and "Retry-After" in res.headers
