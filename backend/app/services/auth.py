"""Account authentication use cases (self-hosted).

Runs on the privileged DB session: the caller isn't signed in yet for most of these.
Security notes
- Unknown email, wrong password and password-less (migrated) accounts all fail the same
  way, after the same Argon2 work, so responses don't reveal which accounts exist.
- Register / forgot-password / resend answer "accepted" whether or not the email exists.
- Refresh tokens rotate on every use. A rotated token presented again after a short grace
  period means it was copied: the whole session family is revoked.
- Security events are logged with user ids only, never emails, passwords or tokens.
"""

import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.security import (
    EXPIRED,
    INVALID,
    AuthError,
    hash_password,
    issue_access_token,
    new_opaque_token,
    password_needs_rehash,
    token_digest,
    verify_password,
)
from app.models import AuthSession, AuthToken, ConsentRecord, Profile, User
from app.schemas.auth import RegisterRequest
from app.services import email_templates, supabase_auth
from app.services.mailer import MailDeliveryError, Mailer

security_log = logging.getLogger("app.security")
mail_log = logging.getLogger("app.mail")

# Another tab may refresh with the same cookie a moment after us; don't treat that as theft.
ROTATION_GRACE = timedelta(seconds=20)

LOGIN_FAILED = "이메일 또는 비밀번호가 올바르지 않아요."


def _now() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class IssuedSession:
    user: User
    family_id: uuid.UUID
    access_token: str
    access_expires_in: int
    refresh_token: str
    refresh_expires_in: int


class EmailNotVerifiedError(AppError):
    def __init__(self) -> None:
        super().__init__(
            403, "email_not_verified", "이메일 인증을 마친 뒤 로그인해 주세요. 인증 메일을 다시 받을 수 있어요."
        )


class InvalidLinkError(AppError):
    def __init__(self) -> None:
        super().__init__(400, "invalid_or_expired_token", "링크가 만료되었거나 이미 사용되었어요. 다시 요청해 주세요.")


# --- email tokens ---
def _issue_email_token(db: Session, settings: Settings, user: User, purpose: str) -> str:
    # A new link replaces older unused ones of the same kind.
    db.execute(
        update(AuthToken)
        .where(AuthToken.user_id == user.id, AuthToken.purpose == purpose, AuthToken.used_at.is_(None))
        .values(used_at=_now())
    )
    ttl = (
        timedelta(hours=settings.email_verification_expire_hours)
        if purpose == "verify_email"
        else timedelta(minutes=settings.password_reset_expire_minutes)
    )
    token = new_opaque_token()
    db.add(AuthToken(user_id=user.id, purpose=purpose, token_hash=token_digest(token), expires_at=_now() + ttl))
    db.flush()
    return token


def _consume_email_token(db: Session, token: str, purpose: str, settings: Settings | None = None) -> User:
    """Marks the one-time token used. With AUTH_EMAIL_PROVIDER=supabase the page posts
    `<token>.<supabase code>`; the code is checked against Supabase while the token row is locked,
    so two requests with the same link can't both succeed."""
    link = None
    if settings is not None and settings.supabase_auth_email:
        link = supabase_auth.split_link_token(token)
        if link is None:  # a bare token is not enough: the Supabase email must have been opened
            raise InvalidLinkError()
        token = link[0]
    row = db.execute(
        select(AuthToken)
        .where(AuthToken.token_hash == token_digest(token), AuthToken.purpose == purpose)
        .with_for_update()
    ).scalar_one_or_none()
    if row is None or row.used_at is not None or row.expires_at <= _now():
        raise InvalidLinkError()
    user = db.get(User, row.user_id)
    if user is None:
        raise InvalidLinkError()
    if link is not None and settings is not None:
        _confirm_supabase_link(settings, link, purpose, user)
    row.used_at = _now()
    return user


def _confirm_supabase_link(settings: Settings, link: tuple[str, str], purpose: str, user: User) -> None:
    client = supabase_auth.client_factory(settings)
    try:
        client.confirm(link[0], link[1], purpose, user.email)
    except supabase_auth.SupabaseLinkError as exc:
        security_log.warning("Supabase link rejected user_id=%s purpose=%s: %s", user.id, purpose, exc)
        raise InvalidLinkError() from exc
    except supabase_auth.SupabaseUnavailableError as exc:
        security_log.warning("Supabase unreachable while checking a link user_id=%s (%s)", user.id, exc)
        raise AppError(
            503, "email_service_unavailable", "인증 서비스에 연결하지 못했어요. 잠시 후 같은 링크로 다시 시도해 주세요."
        ) from exc
    finally:
        client.close()


def _user_by_email(db: Session, email: str, lock: bool = False) -> User | None:
    stmt = select(User).where(User.email == email)
    if lock:
        stmt = stmt.with_for_update()
    return db.execute(stmt).scalar_one_or_none()


# --- registration & verification ---
@dataclass(frozen=True)
class OutgoingMail:
    """Built inside the transaction, sent after commit (background task or worker queue).

    kind: one of email_templates.KINDS. The token (one-time link secret) is only rendered into
    the message, never logged.
    """

    kind: str
    email: str
    token: str | None = None
    locale: str = "ko"

    def via_supabase(self, settings: Settings) -> bool:
        return settings.supabase_auth_email and self.kind in supabase_auth.KINDS and self.token is not None

    def send(self, mailer: Mailer, settings: Settings, strict: bool = False) -> None:
        """`strict` (worker): delivery errors are raised for retry instead of only logged."""
        if self.via_supabase(settings):
            assert self.token is not None
            client = supabase_auth.client_factory(settings)
            try:
                flow = client.send_link(self.kind, self.email, self.token)
                mail_log.info("Auth email requested from Supabase kind=%s flow=%s", self.kind, flow)
            except MailDeliveryError as exc:
                mail_log.error("Supabase auth email failed kind=%s (%s, transient=%s)", self.kind, exc, exc.transient)
                if strict:
                    raise
            finally:
                client.close()
            return
        rendered = email_templates.render(settings, self.kind, self.locale, self.token)
        mailer.send(self.email, rendered.subject, rendered.text, rendered.html)


def _locale(db: Session, user_id: uuid.UUID) -> str:
    return db.execute(select(Profile.locale).where(Profile.id == user_id)).scalar_one_or_none() or "ko"


def register(db: Session, settings: Settings, body: RegisterRequest, user_agent: str | None) -> OutgoingMail:
    if body.terms_version != settings.terms_version or body.privacy_version != settings.privacy_version:
        raise AppError(409, "outdated_document", "약관이 새로 바뀌었어요. 화면을 새로 고친 뒤 다시 확인해 주세요.")
    existing = _user_by_email(db, body.email)
    if existing is not None:
        hash_password(body.password)  # same cost as a real signup
        security_log.info("Signup attempted for existing account user_id=%s", existing.id)
        if existing.email_verified_at is None:
            token = _issue_email_token(db, settings, existing, "verify_email")
            return OutgoingMail("verify", existing.email, token, _locale(db, existing.id))
        return OutgoingMail("already_registered", existing.email, locale=_locale(db, existing.id))

    user = User(email=body.email, password_hash=hash_password(body.password), password_changed_at=_now())
    db.add(user)
    db.flush()
    db.add(Profile(id=user.id, display_name=body.display_name))
    db.flush()
    agent = user_agent[:512] if user_agent else None
    for kind, version in (("terms", body.terms_version), ("privacy", body.privacy_version)):
        db.add(
            ConsentRecord(
                user_id=user.id,
                consent_type=kind,
                document_version=version,
                granted=True,
                context={"source": "signup"},
                user_agent=agent,
            )
        )
    token = _issue_email_token(db, settings, user, "verify_email")
    security_log.info("Account created user_id=%s", user.id)
    return OutgoingMail("verify", user.email, token)


def verify_email(db: Session, token: str, settings: Settings | None = None) -> None:
    user = _consume_email_token(db, token, "verify_email", settings)
    if user.email_verified_at is None:
        user.email_verified_at = _now()
    security_log.info("Email verified user_id=%s", user.id)


def resend_verification(db: Session, settings: Settings, email: str) -> OutgoingMail | None:
    user = _user_by_email(db, email)
    if user is None or user.email_verified_at is not None:
        return None
    token = _issue_email_token(db, settings, user, "verify_email")
    return OutgoingMail("verify_resend", user.email, token, _locale(db, user.id))


# --- sessions ---
def _start_session(
    db: Session, settings: Settings, user: User, user_agent: str | None, family_id: uuid.UUID | None = None
) -> IssuedSession:
    family = family_id or uuid.uuid4()
    refresh = new_opaque_token()
    refresh_ttl = timedelta(days=settings.refresh_token_expire_days)
    db.add(
        AuthSession(
            user_id=user.id,
            family_id=family,
            token_hash=token_digest(refresh),
            user_agent=user_agent[:512] if user_agent else None,
            expires_at=_now() + refresh_ttl,
        )
    )
    db.flush()
    access, access_ttl = issue_access_token(settings, user.id, family)
    return IssuedSession(user, family, access, access_ttl, refresh, int(refresh_ttl.total_seconds()))


def _revoke_family(db: Session, family_id: uuid.UUID, reason: str) -> None:
    db.execute(
        update(AuthSession)
        .where(AuthSession.family_id == family_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=_now(), revoked_reason=reason)
    )


def revoke_all_sessions(db: Session, user_id: uuid.UUID, reason: str, keep_family: uuid.UUID | None = None) -> None:
    stmt = update(AuthSession).where(AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None))
    if keep_family is not None:
        stmt = stmt.where(AuthSession.family_id != keep_family)
    db.execute(stmt.values(revoked_at=_now(), revoked_reason=reason))


def login(db: Session, settings: Settings, email: str, password: str, user_agent: str | None) -> IssuedSession:
    user = _user_by_email(db, email)
    if not verify_password(user.password_hash if user else None, password) or user is None:
        security_log.warning("Login failed user_id=%s", user.id if user else "unknown")
        raise AuthError("invalid_credentials", LOGIN_FAILED)
    if user.email_verified_at is None:
        raise EmailNotVerifiedError()
    if user.password_hash and password_needs_rehash(user.password_hash):
        user.password_hash = hash_password(password)
    user.last_login_at = _now()
    security_log.info("Login succeeded user_id=%s", user.id)
    return _start_session(db, settings, user, user_agent)


def refresh(db: Session, settings: Settings, refresh_token: str | None, user_agent: str | None) -> IssuedSession:
    if not refresh_token:
        raise AuthError("unauthorized", EXPIRED)
    row = db.execute(
        select(AuthSession).where(AuthSession.token_hash == token_digest(refresh_token)).with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise AuthError("invalid_token", INVALID)
    now = _now()
    if row.revoked_at is not None:
        if row.revoked_reason == "rotated" and now - row.revoked_at <= ROTATION_GRACE:
            # Concurrent refresh from another tab: its new cookie is already in the browser.
            raise AuthError("refresh_superseded", EXPIRED)
        if row.revoked_reason == "rotated":
            _revoke_family(db, row.family_id, "reuse_detected")
            security_log.warning("Refresh token reuse detected; session revoked user_id=%s", row.user_id)
            owner = db.get(User, row.user_id)
            error = AuthError("invalid_token", INVALID)
            if owner is not None:
                error.alert_mail = OutgoingMail("security_alert", owner.email, locale=_locale(db, owner.id))  # type: ignore[attr-defined]
            raise error
        raise AuthError("invalid_token", INVALID)
    if row.expires_at <= now:
        raise AuthError("token_expired", EXPIRED)
    user = db.get(User, row.user_id)
    if user is None:
        raise AuthError("invalid_token", INVALID)
    row.revoked_at = now
    row.revoked_reason = "rotated"
    db.flush()
    return _start_session(db, settings, user, user_agent, family_id=row.family_id)


def logout(db: Session, refresh_token: str | None, family_id: uuid.UUID | None) -> None:
    if refresh_token:
        row = db.execute(
            select(AuthSession).where(AuthSession.token_hash == token_digest(refresh_token))
        ).scalar_one_or_none()
        if row is not None:
            family_id = row.family_id
    if family_id is not None:
        _revoke_family(db, family_id, "logout")


def session_is_active(db: Session, user_id: uuid.UUID, family_id: uuid.UUID) -> bool:
    return (
        db.execute(
            select(AuthSession.id)
            .where(
                AuthSession.family_id == family_id,
                AuthSession.user_id == user_id,
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > _now(),
            )
            .limit(1)
        ).first()
        is not None
    )


# --- passwords ---
def forgot_password(db: Session, settings: Settings, email: str) -> OutgoingMail | None:
    user = _user_by_email(db, email)
    if user is None:
        return None
    security_log.info("Password reset requested user_id=%s", user.id)
    token = _issue_email_token(db, settings, user, "reset_password")
    return OutgoingMail("reset", user.email, token, _locale(db, user.id))


def reset_password(db: Session, token: str, new_password: str, settings: Settings | None = None) -> OutgoingMail:
    user = _consume_email_token(db, token, "reset_password", settings)
    user.password_hash = hash_password(new_password)
    user.password_changed_at = _now()
    # Opening the emailed link proves the address.
    if user.email_verified_at is None:
        user.email_verified_at = _now()
    revoke_all_sessions(db, user.id, "password_changed")
    security_log.info("Password reset completed; all sessions revoked user_id=%s", user.id)
    return OutgoingMail("password_changed", user.email, locale=_locale(db, user.id))


def change_password(
    db: Session, user_id: uuid.UUID, family_id: uuid.UUID, current_password: str, new_password: str
) -> OutgoingMail:
    user = db.get(User, user_id, with_for_update=True)
    if user is None or not verify_password(user.password_hash, current_password):
        security_log.warning("Password change rejected user_id=%s", user_id)
        raise AppError(400, "invalid_current_password", "현재 비밀번호가 올바르지 않아요.")
    user.password_hash = hash_password(new_password)
    user.password_changed_at = _now()
    revoke_all_sessions(db, user.id, "password_changed", keep_family=family_id)
    security_log.info("Password changed; other sessions revoked user_id=%s", user.id)
    return OutgoingMail("password_changed", user.email, locale=_locale(db, user.id))


def delete_account(db: Session, user_id: uuid.UUID, confirm_email: str, password: str) -> OutgoingMail | None:
    user = db.get(User, user_id, with_for_update=True)
    if user is None:
        return None
    if confirm_email.strip().lower() != user.email:
        raise AppError(422, "confirmation_mismatch", "입력한 이메일이 계정 이메일과 달라요.")
    if not verify_password(user.password_hash, password):
        raise AppError(400, "invalid_current_password", "비밀번호가 올바르지 않아요.")
    # Uploaded files are removed by the caller after this commits (see api/v1/me.py).
    farewell = OutgoingMail("account_deleted", user.email, locale=_locale(db, user.id))
    db.delete(user)  # profiles and all user data cascade in the database
    security_log.info("Account deleted user_id=%s", user_id)
    return farewell


def session_user(db: Session, user_id: uuid.UUID) -> tuple[User, Profile] | None:
    row = db.execute(select(User, Profile).join(Profile, Profile.id == User.id).where(User.id == user_id)).first()
    return (row[0], row[1]) if row else None
