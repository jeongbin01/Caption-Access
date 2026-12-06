"""Outgoing email, chosen by MAIL_PROVIDER:

- smtp:    the configured SMTP server (Naver, Mailjet, AWS SES, ...). Production allows only this.
- mailpit: the local development inbox (http://localhost:8025), never in production.
- outbox:  .eml files in MAIL_OUTBOX_DIR (development).
- disabled: nothing is sent (logged).

A failed SMTP delivery is never redirected to the development inbox. TLS certificates are always
verified (system CA store, hostname check). Messages are multipart (plain text + HTML) with the
headers mailbox providers expect. Bodies (which hold one-time tokens) are never logged.
"""

import logging
import smtplib
import ssl
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from email import policy as email_policy
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid
from functools import lru_cache
from pathlib import Path
from typing import Protocol

from app.core.config import Settings, get_settings

logger = logging.getLogger("app.mail")


class Mailer(Protocol):
    configured: bool

    def send(self, to: str, subject: str, body: str, html: str | None = None) -> None: ...


class MailDeliveryError(Exception):
    """`transient`: worth retrying later (connection problems, 4xx replies)."""

    def __init__(self, reason: str, transient: bool) -> None:
        super().__init__(reason)
        self.transient = transient


def sender_address(settings: Settings) -> str:
    return settings.smtp_from_email or settings.smtp_user or "no-reply@caption-access.local"


# Headers are not folded below the SMTP line limit: Python 3.11 folds long non-ASCII subjects
# into several encoded words at a space, and strict clients (RFC 2047) then drop that space.
_POLICY = email_policy.default.clone(max_line_length=998)


def build_message(settings: Settings, to: str, subject: str, body: str, html: str | None = None) -> EmailMessage:
    sender = sender_address(settings)
    msg = EmailMessage(policy=_POLICY)
    msg["From"] = formataddr((settings.smtp_from_name, sender))
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=False)
    msg["Message-ID"] = make_msgid(domain=sender.rpartition("@")[2] or "localhost")
    if settings.smtp_reply_to:
        msg["Reply-To"] = settings.smtp_reply_to
    # Transactional mail: tell servers not to send vacation replies back.
    msg["Auto-Submitted"] = "auto-generated"
    msg["X-Auto-Response-Suppress"] = "All"
    msg.set_content(body)
    if html:
        msg.add_alternative(html, subtype="html")
    return msg


@dataclass(frozen=True)
class SmtpTarget:
    host: str
    port: int
    use_ssl: bool
    starttls: bool
    user: str | None
    password: str | None
    timeout: int

    @classmethod
    def from_settings(cls, s: Settings) -> "SmtpTarget":
        return cls(
            s.smtp_host or "", s.smtp_port, s.smtp_use_ssl, s.smtp_starttls and not s.smtp_use_ssl, s.smtp_user,
            s.smtp_password.get_secret_value() if s.smtp_password else None, s.smtp_timeout_seconds,
        )  # fmt: skip

    @classmethod
    def mailpit(cls, s: Settings) -> "SmtpTarget":
        return cls(s.mailpit_host, s.mailpit_port, False, False, None, None, s.smtp_timeout_seconds)


class SmtpMailer:
    """`strict=False` (in-request delivery) logs failures; `strict=True` (worker) raises them for retry."""

    configured = True

    def __init__(self, settings: Settings, strict: bool = False, target: SmtpTarget | None = None) -> None:
        self._s = settings
        self._strict = strict
        self._t = target or SmtpTarget.from_settings(settings)

    def send(self, to: str, subject: str, body: str, html: str | None = None) -> None:
        try:
            self.deliver(build_message(self._s, to, subject, body, html))
        except MailDeliveryError as exc:
            logger.error("Email delivery failed via %s (%s, transient=%s)", self._t.host, exc, exc.transient)
            if self._strict:
                raise

    def deliver(self, msg: EmailMessage) -> None:
        t = self._t
        context = ssl.create_default_context()  # verifies the certificate chain and host name
        try:
            if t.use_ssl:
                with smtplib.SMTP_SSL(t.host, t.port, context=context, timeout=t.timeout) as smtp:
                    self._login_and_send(smtp, msg)
            else:
                with smtplib.SMTP(t.host, t.port, timeout=t.timeout) as smtp:
                    if t.starttls:
                        smtp.starttls(context=context)
                    self._login_and_send(smtp, msg)
        except smtplib.SMTPAuthenticationError as exc:
            raise MailDeliveryError("authentication failed", transient=False) from exc
        except smtplib.SMTPRecipientsRefused as exc:
            codes = [code for code, _ in exc.recipients.values()]
            raise MailDeliveryError("recipient refused", transient=all(400 <= c < 500 for c in codes)) from exc
        except smtplib.SMTPSenderRefused as exc:
            raise MailDeliveryError(f"sender refused {exc.smtp_code}", transient=400 <= exc.smtp_code < 500) from exc
        except smtplib.SMTPResponseException as exc:
            raise MailDeliveryError(f"SMTP {exc.smtp_code}", transient=400 <= exc.smtp_code < 500) from exc
        except ssl.SSLCertVerificationError as exc:
            raise MailDeliveryError("TLS certificate not trusted", transient=False) from exc
        except (smtplib.SMTPException, OSError) as exc:
            raise MailDeliveryError(type(exc).__name__, transient=True) from exc
        logger.info("Email sent via %s message_id=%s", t.host, msg["Message-ID"])

    def _login_and_send(self, smtp: smtplib.SMTP, msg: EmailMessage) -> None:
        if self._t.user and self._t.password:
            smtp.login(self._t.user, self._t.password)
        smtp.send_message(msg)


class OutboxMailer:
    """Writes each email to a file instead of sending it (local development)."""

    configured = True

    def __init__(self, directory: str, settings: Settings | None = None) -> None:
        self._dir = Path(directory)
        self._settings = settings or get_settings()

    def send(self, to: str, subject: str, body: str, html: str | None = None) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        name = f"{datetime.now(UTC):%Y%m%dT%H%M%S}-{uuid.uuid4().hex[:8]}.eml"
        (self._dir / name).write_bytes(bytes(build_message(self._settings, to, subject, body, html)))
        logger.info("Email written to outbox: %s", name)


class DisabledMailer:
    configured = False

    def send(self, to: str, subject: str, body: str, html: str | None = None) -> None:
        logger.warning("Email not sent: no mail provider is configured")


def build_mailer(settings: Settings, strict: bool = False) -> Mailer:
    provider = settings.effective_mail_provider
    if provider == "smtp" and settings.smtp_host:
        return SmtpMailer(settings, strict)
    if provider == "mailpit" and not settings.is_production:
        return SmtpMailer(settings, strict, SmtpTarget.mailpit(settings))
    if provider == "outbox" and settings.mail_outbox_dir and not settings.is_production:
        return OutboxMailer(settings.mail_outbox_dir, settings)
    return DisabledMailer()


@lru_cache
def get_mailer() -> Mailer:
    return build_mailer(get_settings())
