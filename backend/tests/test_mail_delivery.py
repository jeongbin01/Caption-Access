"""Production email: provider selection, settings validation, templates, errors, queue dispatch."""

import smtplib
import ssl
from email import message_from_bytes, policy
from pathlib import Path
from unittest import mock

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.services import email_templates, mail_delivery
from app.services.auth import OutgoingMail
from app.services.mailer import (
    DisabledMailer,
    MailDeliveryError,
    OutboxMailer,
    SmtpMailer,
    SmtpTarget,
    build_mailer,
    build_message,
)

PROD = {
    "app_env": "production",
    "cors_origins": "https://caption-access.app",
    "app_base_url": "https://caption-access.app",
    "jwt_secret_key": "x" * 40,
    "smtp_host": "in-v3.mailjet.com",
    "smtp_port": 587,
    "smtp_user": "api-key",
    "smtp_password": "p" * 20,
    "smtp_from_email": "no-reply@caption-access.app",
}


def prod(**over: object) -> Settings:
    return Settings(**{**PROD, **over})  # type: ignore[arg-type]


# --- settings & provider selection ---
def test_production_requires_real_encrypted_authenticated_smtp() -> None:
    assert prod().queue_mail is True and prod().effective_mail_provider == "smtp"
    for broken in (
        {"smtp_host": None},
        {"smtp_host": "mailpit"},
        {"mail_provider": "mailpit"},
        {"mail_provider": "outbox"},
        {"smtp_starttls": False},
        {"smtp_password": None},
        {"smtp_from_email": "no-reply@caption-access.local"},
        {"smtp_from_email": "no-reply@example.com"},
        {"app_base_url": "https://localhost:3000"},
        {"app_base_url": "http://caption-access.app"},
    ):
        with pytest.raises(ValidationError):
            prod(**broken)
    assert prod(smtp_port=465, smtp_starttls=False).smtp_use_ssl
    assert prod(smtp_ssl=True, smtp_starttls=False).smtp_use_ssl
    assert Settings().queue_mail is False  # development sends directly


def test_provider_selection(tmp_path: Path) -> None:
    assert isinstance(build_mailer(Settings()), DisabledMailer)
    assert isinstance(build_mailer(Settings(mail_outbox_dir=str(tmp_path))), OutboxMailer)
    mp = build_mailer(Settings(mail_provider="mailpit", smtp_host="smtp.naver.com"))
    assert isinstance(mp, SmtpMailer) and mp._t.host == "mailpit" and mp._t.user is None
    real = build_mailer(Settings(mail_provider="smtp", smtp_host="smtp.naver.com", smtp_port=465))
    assert isinstance(real, SmtpMailer) and real._t.host == "smtp.naver.com" and real._t.use_ssl
    live = build_mailer(prod())
    assert isinstance(live, SmtpMailer) and live._t.host == "in-v3.mailjet.com"


# --- templates ---
@pytest.mark.parametrize("locale", ["ko", "en"])
@pytest.mark.parametrize("kind", email_templates.KINDS)
def test_every_template_renders_text_and_accessible_html(kind: str, locale: str) -> None:
    token = "tok-123" if kind in ("verify", "verify_resend", "reset") else None
    page = email_templates.render(prod(), kind, locale, token)
    assert page.subject.startswith("[Caption Access]")
    assert f'<html lang="{locale}"' in page.html and 'role="presentation"' in page.html
    assert "max-width: 620px" in page.html  # mobile layout
    assert "localhost" not in page.html and "localhost" not in page.text
    footer = "발신 전용" if locale == "ko" else "send-only"
    assert footer in page.text and footer in page.html
    if token:
        assert "https://caption-access.app/" in page.text and "#token=tok-123" in page.html
        assert ("한 번만" if locale == "ko" else "works once") in page.text


def test_token_kinds_need_a_token_and_links_ignore_request_hosts() -> None:
    with pytest.raises(ValueError):
        email_templates.render(prod(), "verify", "ko", None)
    # A token can't break out of the attribute or inject markup.
    page = email_templates.render(prod(), "reset", "ko", '"><script>alert(1)</script>')
    assert "<script>" not in page.html and "&lt;script&gt;" in page.html
    # Links come only from APP_BASE_URL.
    assert email_templates.safe_link(prod(), "/login") == "https://caption-access.app/login"
    broken = prod()
    object.__setattr__(broken, "app_base_url", "http://localhost:3000")
    with pytest.raises(email_templates.UnsafeLinkError):
        email_templates.safe_link(broken, "/login")


def test_message_has_text_html_and_deliverability_headers() -> None:
    s = prod()
    page = email_templates.render(s, "verify", "ko", "abc")
    raw = bytes(build_message(s, "user@naver.com", page.subject, page.text, page.html))
    msg = message_from_bytes(raw, policy=policy.default)
    assert msg["From"] == "Caption Access <no-reply@caption-access.app>"
    assert msg["Message-ID"].endswith("@caption-access.app>") and msg["Date"]
    assert msg["Auto-Submitted"] == "auto-generated"
    assert "#token=abc" in msg.get_body(("plain",)).get_content()
    assert "이메일 인증하기" in msg.get_body(("html",)).get_content()
    # One encoded word: strict RFC 2047 decoders keep the spaces between Korean words.
    subject_line = next(line for line in raw.decode().splitlines() if line.startswith("Subject:"))
    assert subject_line.count("=?utf-8?") == 1


# --- SMTP errors ---
class FakeSmtp:
    error: Exception | None = None
    sent: list = []
    starttls_called = False

    def __init__(self, *args, **kwargs) -> None:  # noqa: ANN002, ANN003
        pass

    def __enter__(self) -> "FakeSmtp":
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def starttls(self, context=None) -> None:  # noqa: ANN001
        assert context is not None and context.verify_mode == ssl.CERT_REQUIRED and context.check_hostname
        FakeSmtp.starttls_called = True

    def login(self, user: str, password: str) -> None:
        pass

    def send_message(self, msg) -> None:  # noqa: ANN001
        if FakeSmtp.error:
            raise FakeSmtp.error
        FakeSmtp.sent.append(msg)


@pytest.mark.parametrize(
    ("error", "transient"),
    [
        (smtplib.SMTPAuthenticationError(535, b"bad credentials"), False),
        (smtplib.SMTPResponseException(421, b"try later"), True),
        (smtplib.SMTPResponseException(550, b"rejected"), False),
        (smtplib.SMTPSenderRefused(553, b"sender not allowed", "a@b.c"), False),
        (smtplib.SMTPServerDisconnected("gone"), True),
        (ConnectionRefusedError("refused"), True),
        (ssl.SSLCertVerificationError("bad cert"), False),
        (smtplib.SMTPRecipientsRefused({"a@b.c": (450, b"busy")}), True),
        (smtplib.SMTPRecipientsRefused({"a@b.c": (550, b"no such user")}), False),
    ],
)
def test_delivery_errors_are_classified(error: Exception, transient: bool) -> None:
    FakeSmtp.error = error
    with mock.patch("smtplib.SMTP", FakeSmtp):
        with pytest.raises(MailDeliveryError) as info:
            SmtpMailer(prod(), strict=True).send("user@naver.com", "제목", "본문")
        assert info.value.transient is transient
        SmtpMailer(prod()).send("user@naver.com", "제목", "본문")  # in-request delivery never raises
    FakeSmtp.error = None


def test_starttls_verifies_certificates() -> None:
    FakeSmtp.starttls_called = False
    with mock.patch("smtplib.SMTP", FakeSmtp):
        SmtpMailer(prod(), strict=True).send("user@naver.com", "제목", "본문")
    assert FakeSmtp.starttls_called
    target = SmtpTarget.from_settings(prod(smtp_port=465, smtp_starttls=False))
    assert target.use_ssl and not target.starttls


# --- dispatch & worker ---
def test_dispatch_queues_in_production_and_falls_back_when_broker_is_down() -> None:
    s = prod()
    mail = OutgoingMail("verify", "user@naver.com", "tok", "en")
    smtp = SmtpMailer(s)
    with (
        mock.patch("app.workers.celery_app.celery_app.send_task") as send_task,
        mock.patch.object(smtp, "send") as direct,
    ):
        mail_delivery.dispatch(mail, smtp, s)
        send_task.assert_called_once_with("mail.send_auth", args=["verify", "user@naver.com", "tok", "en"])
        direct.assert_not_called()
        send_task.side_effect = ConnectionError("redis down")
        mail_delivery.dispatch(mail, smtp, s)
        direct.assert_called_once()
    with (
        mock.patch("app.workers.celery_app.celery_app.send_task") as send_task,
        mock.patch.object(smtp, "send") as direct,
    ):
        mail_delivery.dispatch(mail, smtp, Settings())
        send_task.assert_not_called()
        direct.assert_called_once()


def test_worker_task_retries_transient_and_gives_up_on_permanent() -> None:
    from celery.exceptions import Retry

    from app.workers.tasks import send_auth_mail

    with mock.patch("app.workers.tasks.get_settings", return_value=prod()), mock.patch("smtplib.SMTP", FakeSmtp):
        FakeSmtp.sent = []
        assert send_auth_mail.run("verify", "user@naver.com", "tok", "ko") == "sent"
        sent = FakeSmtp.sent[0]
        assert "#token=tok" in sent.get_body(("plain",)).get_content()
        assert sent.get_body(("html",)) is not None
        FakeSmtp.error = smtplib.SMTPServerDisconnected("gone")
        with mock.patch.object(send_auth_mail, "retry", side_effect=Retry()) as retry, pytest.raises(Retry):
            send_auth_mail.run("verify", "user@naver.com", "tok")
        assert retry.call_args.kwargs["countdown"] == 30
        FakeSmtp.error = smtplib.SMTPAuthenticationError(535, b"bad")
        assert send_auth_mail.run("verify", "user@naver.com", "tok") == "failed"
    FakeSmtp.error = None
