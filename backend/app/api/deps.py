"""Shared FastAPI dependencies: settings, authentication, user-scoped DB sessions."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import APIKeyCookie, HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import event, text
from sqlalchemy.orm import Session, SessionTransaction

from app.core.config import Settings
from app.core.cookies import ACCESS_COOKIE, CSRF_HEADER, UNSAFE_METHODS, csrf_token_for
from app.core.errors import AppError
from app.core.rate_limit import RateLimiter, get_rate_limiter
from app.core.security import EXPIRED, AuthError, AuthNotConfiguredError, AuthUser, same_token, verify_access_token
from app.db.session import get_db, get_session_factory
from app.services import auth as auth_service
from app.services.mailer import Mailer, build_mailer


def get_app_settings(request: Request) -> Settings:
    """The settings this app instance was created with (not the process-global default)."""
    return request.app.state.settings


SettingsDep = Annotated[Settings, Depends(get_app_settings)]
# scope="function": commit before the response is sent. With the default ("request") the commit runs
# after the client already has the response, so its next request can miss the write (e.g. a session
# created at login looked revoked to the immediately following call).
Db = Annotated[Session, Depends(get_db, scope="function")]

# Both schemes are documented in OpenAPI; either one authenticates.
bearer_scheme = HTTPBearer(auto_error=False, description="Access token (API clients)")
cookie_scheme = APIKeyCookie(name=ACCESS_COOKIE, auto_error=False, description="Access token cookie (browser)")


class MissingTokenError(AppError):
    def __init__(self) -> None:
        super().__init__(401, "unauthorized", "로그인이 필요해요.")


class CsrfError(AppError):
    def __init__(self) -> None:
        super().__init__(403, "csrf_failed", "보안 확인에 실패했어요. 페이지를 새로 고친 뒤 다시 시도해 주세요.")


def require_auth_configured(settings: SettingsDep) -> Settings:
    if not settings.auth_configured:
        raise AuthNotConfiguredError()
    return settings


AuthSettings = Annotated[Settings, Depends(require_auth_configured)]


def get_mailer(settings: SettingsDep) -> Mailer:
    return build_mailer(settings)


def get_limiter() -> RateLimiter:
    return get_rate_limiter()


MailerDep = Annotated[Mailer, Depends(get_mailer)]
LimiterDep = Annotated[RateLimiter, Depends(get_limiter)]


def get_current_user(
    request: Request,
    settings: AuthSettings,
    db: Db,
    bearer: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
    cookie: Annotated[str | None, Depends(cookie_scheme)],
) -> AuthUser:
    if bearer is not None and bearer.scheme.lower() == "bearer" and bearer.credentials:
        token, via_cookie = bearer.credentials, False
    elif cookie:
        token, via_cookie = cookie, True
    else:
        raise MissingTokenError()
    user = verify_access_token(settings, token)
    # Logout, password change and reuse detection end the session before the token expires.
    if not auth_service.session_is_active(db, user.id, user.session_id):
        raise AuthError("session_revoked", EXPIRED)
    if via_cookie and request.method in UNSAFE_METHODS:
        if not same_token(request.headers.get(CSRF_HEADER), csrf_token_for(settings, user.session_id)):
            raise CsrfError()
    return user


CurrentUser = Annotated[AuthUser, Depends(get_current_user)]


def _apply_user_role(session: Session, user: AuthUser) -> None:
    """Every transaction on this session runs as the `authenticated` role with
    `ca.user_id` set, so RLS applies to API queries too (defense in depth)."""

    @event.listens_for(session, "after_begin")
    def _set_role(sess: Session, _tx: SessionTransaction, connection) -> None:  # noqa: ANN001
        connection.execute(text("select set_config('ca.user_id', :uid, true)"), {"uid": str(user.id)})
        connection.execute(text("set local role authenticated"))


def get_user_db(user: CurrentUser) -> Iterator[Session]:
    session = get_session_factory()()
    _apply_user_role(session, user)
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


UserDb = Annotated[Session, Depends(get_user_db, scope="function")]


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"
