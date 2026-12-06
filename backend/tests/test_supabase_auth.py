"""Supabase Auth link emails (AUTH_EMAIL_PROVIDER=supabase), against an in-memory GoTrue. No network."""

import logging
from collections.abc import Iterator

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.services import supabase_auth
from app.services.auth import OutgoingMail
from app.services.mail_delivery import dispatch
from app.services.mailer import DisabledMailer, MailDeliveryError
from app.services.supabase_auth import SupabaseAuthClient, SupabaseLinkError, SupabaseUnavailableError
from tests.fake_supabase import FAKE_KEY, FAKE_URL, FakeSupabase

SECRET = "x" * 40
RID = "A" * 43
OTHER_RID = "B" * 43


def _settings(**over: object) -> Settings:
    base = {
        "app_env": "test",
        "jwt_secret_key": SECRET,
        "auth_email_provider": "supabase",
        "supabase_url": FAKE_URL,
        "supabase_publishable_key": FAKE_KEY,
    }
    return Settings(**{**base, **over})


@pytest.fixture
def fake() -> Iterator[FakeSupabase]:
    fake = FakeSupabase()
    old = supabase_auth.client_factory.transport
    supabase_auth.client_factory.transport = fake.transport
    yield fake
    supabase_auth.client_factory.transport = old


def _client(fake: FakeSupabase, **over: object) -> SupabaseAuthClient:
    return SupabaseAuthClient(_settings(**over), fake.transport)


# --- settings ---
def test_settings_default_keeps_existing_mail() -> None:
    s = Settings(app_env="test")
    assert s.auth_email_provider == "mail" and not s.supabase_auth_email


def test_settings_require_url_and_key_and_refuse_secret_keys() -> None:
    with pytest.raises(ValidationError, match="SUPABASE_URL"):
        Settings(app_env="test", auth_email_provider="supabase")
    with pytest.raises(ValidationError, match="https"):
        _settings(supabase_url="http://abc.supabase.co")
    with pytest.raises(ValidationError) as exc:
        _settings(supabase_publishable_key="sb_secret_abcdefghijklmnop")
    # get_settings() prints only the messages (never pydantic's input echo): no key in them.
    assert all("sb_secret_abcdefghijklmnop" not in e["msg"] for e in exc.value.errors())
    service_jwt = "eyJhbGciOiJIUzI1NiJ9.eyJyb2xlIjoic2VydmljZV9yb2xlIn0.sig"  # {"role":"service_role"}
    with pytest.raises(ValidationError, match="공개 키"):
        _settings(supabase_publishable_key=service_jwt)
    assert _settings(supabase_url=FAKE_URL + "/").supabase_url == FAKE_URL


# --- link tokens ---
def test_split_link_token_accepts_only_rid_dot_uuid() -> None:
    code = "0b6f3c1e-2a4d-4c8e-9f10-1234567890ab"
    assert supabase_auth.split_link_token(f"{RID}.{code}") == (RID, code)
    for bad in (RID, f"{RID}.", f".{code}", f"{RID}.eyJhbGciOi", f"{RID}.{code}.x", "eyJ.a.b"):
        assert supabase_auth.split_link_token(bad) is None


def test_pkce_verifier_is_bound_to_the_token_and_the_server_key() -> None:
    s = _settings()
    v = supabase_auth.pkce_verifier(s, RID)
    assert len(v) == 43 and v == supabase_auth.pkce_verifier(s, RID)
    assert v != supabase_auth.pkce_verifier(s, OTHER_RID)
    assert v != supabase_auth.pkce_verifier(_settings(jwt_secret_key="y" * 40), RID)


# --- sending ---
def test_new_address_gets_the_signup_confirmation(fake: FakeSupabase) -> None:
    assert _client(fake).send_link("verify", "new@example.com", RID) == "signup"
    mail = fake.last_email("new@example.com")
    assert mail.flow == "email/signup"
    assert mail.redirect_to == f"http://localhost:3000/auth/verify-email?rid={RID}"
    assert mail.challenge == supabase_auth.pkce_challenge(supabase_auth.pkce_verifier(_settings(), RID))


def test_confirmed_address_gets_a_magic_link_for_verification_and_recovery_for_reset(fake: FakeSupabase) -> None:
    fake.users["old@example.com"] = {"id": "u1", "confirmed": True}
    assert _client(fake).send_link("verify_resend", "old@example.com", RID) == "magiclink"
    assert _client(fake).send_link("reset", "old@example.com", OTHER_RID) == "recovery"
    mail = fake.last_email("old@example.com")
    assert mail.flow == "recovery" and mail.redirect_to.endswith(f"/reset-password/update?rid={OTHER_RID}")
    assert fake.calls == ["/signup", "/otp", "/signup", "/recover"]


def test_real_password_is_never_sent(fake: FakeSupabase) -> None:
    seen: list[bytes] = []
    inner = fake.transport

    class Spy(type(inner)):  # type: ignore[misc]
        def handle_request(self, request):  # noqa: ANN001, ANN202
            seen.append(request.content)
            return inner.handle_request(request)

    SupabaseAuthClient(_settings(), Spy(fake._handle)).send_link("verify", "a@example.com", RID)
    assert seen and all(b"test-pass-1234" not in body for body in seen)


@pytest.mark.parametrize(
    ("fail", "transient"),
    [("connect", True), ("timeout", False), (429, False), (503, True), (400, False)],
)
def test_send_errors(fake: FakeSupabase, fail: object, transient: bool) -> None:
    fake.fail = fail
    with pytest.raises(MailDeliveryError) as exc:
        _client(fake).send_link("reset", "a@example.com", RID)
    assert exc.value.transient is transient
    assert (fail != 429) or "rate limited" in str(exc.value)


def test_outgoing_mail_uses_supabase_only_for_link_kinds(fake: FakeSupabase) -> None:
    class Capture:
        configured = True
        sent: list[str] = []

        def send(self, to: str, subject: str, body: str, html: str | None = None) -> None:
            self.sent.append(subject)

    s, mailer = _settings(), Capture()
    OutgoingMail("verify", "a@example.com", RID).send(mailer, s)
    OutgoingMail("password_changed", "a@example.com").send(mailer, s)
    assert [m.flow for m in fake.outbox] == ["email/signup"]
    assert len(mailer.sent) == 1  # the notice still goes through MAIL_PROVIDER


def test_supabase_failures_are_logged_or_raised_for_the_worker(
    fake: FakeSupabase, caplog: pytest.LogCaptureFixture
) -> None:
    fake.fail = 429
    mail = OutgoingMail("reset", "secret-person@example.com", RID)
    with caplog.at_level(logging.ERROR, logger="app.mail"):
        mail.send(DisabledMailer(), _settings())  # API: logged, never raised
    assert "rate limited" in caplog.text
    assert "secret-person" not in caplog.text and RID not in caplog.text
    with pytest.raises(MailDeliveryError):
        mail.send(DisabledMailer(), _settings(), strict=True)


def test_dispatch_queues_supabase_mail_for_the_worker(monkeypatch: pytest.MonkeyPatch, fake: FakeSupabase) -> None:
    sent: list[tuple] = []

    class App:
        def send_task(self, name: str, args: list) -> None:
            sent.append((name, args))

    import app.workers.celery_app as celery_module

    monkeypatch.setattr(celery_module, "celery_app", App())
    dispatch(OutgoingMail("verify", "a@example.com", RID), DisabledMailer(), _settings(mail_via_worker=True))
    assert sent and sent[0][1][0] == "verify" and not fake.calls


# --- confirming ---
def _opened(fake: FakeSupabase, kind: str, email: str, rid: str = RID, **open_kw: object) -> str:
    _client(fake).send_link(kind, email, rid)
    return fake.open_link(fake.last_email(email), **open_kw)  # type: ignore[arg-type]


def test_confirm_accepts_the_link_of_this_request_and_signs_out(fake: FakeSupabase) -> None:
    code = _opened(fake, "verify", "a@example.com")
    _client(fake).confirm(RID, code, "verify_email", "A@example.com")
    assert fake.logouts == 1


def test_confirm_reset_with_recovery_flow(fake: FakeSupabase) -> None:
    fake.users["a@example.com"] = {"id": "u1", "confirmed": True}
    code = _opened(fake, "reset", "a@example.com")
    _client(fake).confirm(RID, code, "reset_password", "a@example.com")


def test_used_code_is_refused(fake: FakeSupabase) -> None:
    code = _opened(fake, "verify", "a@example.com")
    _client(fake).confirm(RID, code, "verify_email", "a@example.com")
    with pytest.raises(SupabaseLinkError, match="404"):
        _client(fake).confirm(RID, code, "verify_email", "a@example.com")


def test_expired_and_unknown_codes_are_refused(fake: FakeSupabase) -> None:
    code = _opened(fake, "verify", "a@example.com", expired=True)
    with pytest.raises(SupabaseLinkError, match="flow_state_expired"):
        _client(fake).confirm(RID, code, "verify_email", "a@example.com")
    with pytest.raises(SupabaseLinkError):
        _client(fake).confirm(RID, "0b6f3c1e-2a4d-4c8e-9f10-1234567890ab", "verify_email", "a@example.com")


def test_code_from_another_request_cannot_be_exchanged(fake: FakeSupabase) -> None:
    code = _opened(fake, "verify", "a@example.com", rid=OTHER_RID)
    with pytest.raises(SupabaseLinkError, match="bad_code_verifier"):
        _client(fake).confirm(RID, code, "verify_email", "a@example.com")


def test_link_of_another_address_is_refused(fake: FakeSupabase) -> None:
    code = _opened(fake, "verify", "attacker@example.com")
    with pytest.raises(SupabaseLinkError, match="another address"):
        _client(fake).confirm(RID, code, "verify_email", "victim@example.com")
    assert fake.logouts == 1  # the session is closed even when refused


@pytest.mark.parametrize(
    ("kind", "purpose", "method"),
    [
        ("reset", "verify_email", "recovery"),  # a reset link can't verify
        ("verify", "reset_password", "magiclink"),  # a sign-in link can't reset a password
        ("verify", "reset_password", "password"),  # nor can an ordinary password session
        ("verify", "verify_email", "token_refresh"),
    ],
)
def test_flow_must_match_the_purpose(fake: FakeSupabase, kind: str, purpose: str, method: str) -> None:
    fake.users["a@example.com"] = {"id": "u1", "confirmed": True}
    code = _opened(fake, kind, "a@example.com", method=method)
    with pytest.raises(SupabaseLinkError, match="is not a"):
        _client(fake).confirm(RID, code, purpose, "a@example.com")


def test_supabase_down_is_not_a_bad_link(fake: FakeSupabase) -> None:
    code = _opened(fake, "verify", "a@example.com")
    for fail in ("connect", 503, 429):
        fake.fail = fail
        with pytest.raises(SupabaseUnavailableError):
            _client(fake).confirm(RID, code, "verify_email", "a@example.com")
    fake.fail = None
    _client(fake).confirm(RID, code, "verify_email", "a@example.com")  # the link still works afterwards


# --- templates for the Supabase dashboard ---
def test_supabase_templates_are_korean_accessible_and_keep_the_supabase_link() -> None:
    from app.tools.supabase_templates import templates

    pages = templates(Settings(app_env="test"))
    assert set(pages) == {"confirm-signup", "magic-link", "reset-password"}
    for subject, page in pages.values():
        assert subject.startswith("[Caption Access] ")
        assert page.count('href="{{ .ConfirmationURL }}"') == 2  # button + plain-text fallback
        assert '<html lang="ko"' in page and 'name="viewport"' in page and "@media (max-width: 620px)" in page
        assert 'role="presentation"' in page and "무시해 주세요" in page and "한 번만 사용할 수 있어요" in page
    assert "30분" in pages["reset-password"][1] and "1시간" in pages["confirm-signup"][1]


# --- redirect URLs per environment ---
def test_redirects_follow_app_base_url_and_production_refuses_localhost() -> None:
    from app.services.email_templates import UnsafeLinkError

    prod = _settings().model_copy(update={"app_env": "production", "app_base_url": "https://caption-access.app"})
    assert (
        supabase_auth.redirect_url(prod, "reset", RID) == f"https://caption-access.app/reset-password/update?rid={RID}"
    )
    assert supabase_auth.redirect_url(_settings(), "verify", RID).startswith("http://localhost:3000/auth/verify-email?")
    with pytest.raises(UnsafeLinkError):  # a production link may never point at localhost
        supabase_auth.redirect_url(_settings().model_copy(update={"app_env": "production"}), "verify", RID)


def test_key_token_and_address_never_reach_the_logs(fake: FakeSupabase, caplog: pytest.LogCaptureFixture) -> None:
    with caplog.at_level(logging.DEBUG):
        OutgoingMail("verify", "who@example.com", RID).send(DisabledMailer(), _settings())
        code = fake.open_link(fake.last_email("who@example.com"))
        _client(fake).confirm(RID, code, "verify_email", "who@example.com")
        fake.fail = 429
        OutgoingMail("reset", "who@example.com", RID).send(DisabledMailer(), _settings())
    text = caplog.text
    assert "Supabase" in text and FAKE_KEY not in text and RID not in text and code not in text
    assert "who@example.com" not in text and supabase_auth.pkce_verifier(_settings(), RID) not in text
