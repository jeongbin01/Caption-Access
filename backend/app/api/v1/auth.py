"""Sign-up, sign-in and session endpoints. Tokens are set as HttpOnly cookies only."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Cookie, Depends, Header, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials

from app.api.deps import (
    AuthSettings,
    CurrentUser,
    Db,
    LimiterDep,
    MailerDep,
    SettingsDep,
    bearer_scheme,
    client_ip,
    cookie_scheme,
)
from app.core import rate_limit as rl
from app.core.cookies import REFRESH_COOKIE, clear_auth_cookies, csrf_token_for, set_auth_cookies
from app.core.errors import ErrorResponse
from app.core.security import AuthError, verify_access_token
from app.schemas.auth import (
    AcceptedResponse,
    ChangePasswordRequest,
    EmailBody,
    LoginRequest,
    RegisterRequest,
    ResetPasswordRequest,
    SessionResponse,
    SessionUser,
    TokenRequest,
)
from app.services import auth as service
from app.services import mail_delivery

router = APIRouter(
    prefix="/auth",
    tags=["auth"],
    responses={
        401: {"model": ErrorResponse},
        403: {"model": ErrorResponse},
        429: {"model": ErrorResponse},
        503: {"model": ErrorResponse},
    },
)

UserAgent = Annotated[str | None, Header()]


def _session_response(db: Db, settings: AuthSettings, issued: service.IssuedSession) -> SessionResponse:
    found = service.session_user(db, issued.user.id)
    if found is None:
        raise AuthError("invalid_token", "계정을 찾을 수 없어요. 다시 로그인해 주세요.")
    user, profile = found
    return SessionResponse(
        user=SessionUser(
            id=user.id,
            email=user.email,
            display_name=profile.display_name,
            email_verified=user.email_verified_at is not None,
        ),
        csrf_token=csrf_token_for(settings, issued.family_id),
        access_expires_in=issued.access_expires_in,
    )


def _issue(response: Response, db: Db, settings: AuthSettings, issued: service.IssuedSession) -> SessionResponse:
    set_auth_cookies(
        response,
        settings,
        issued.access_token,
        issued.access_expires_in,
        issued.refresh_token,
        issued.refresh_expires_in,
    )
    response.headers["Cache-Control"] = "no-store"
    return _session_response(db, settings, issued)


@router.post("/register", response_model=AcceptedResponse, status_code=status.HTTP_202_ACCEPTED, summary="회원가입")
def register(
    body: RegisterRequest,
    request: Request,
    db: Db,
    settings: AuthSettings,
    mailer: MailerDep,
    limiter: LimiterDep,
    tasks: BackgroundTasks,
    user_agent: UserAgent = None,
) -> AcceptedResponse:
    """Always answers 202 "accepted"; the account becomes usable after email verification."""
    limiter.hit(rl.REGISTER_PER_IP, client_ip(request))
    limiter.hit(rl.EMAIL_COOLDOWN, body.email)
    limiter.hit(rl.EMAIL_PER_ACCOUNT, body.email)
    mail = service.register(db, settings, body, user_agent)
    tasks.add_task(mail_delivery.dispatch, mail, mailer, settings)
    return AcceptedResponse()


@router.post("/verify-email", status_code=status.HTTP_204_NO_CONTENT, summary="이메일 인증")
def verify_email(body: TokenRequest, db: Db, settings: AuthSettings) -> Response:
    service.verify_email(db, body.token, settings)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/resend-verification",
    response_model=AcceptedResponse,
    status_code=status.HTTP_202_ACCEPTED,
    summary="인증 메일 재전송",
)
def resend_verification(
    body: EmailBody,
    request: Request,
    db: Db,
    settings: AuthSettings,
    mailer: MailerDep,
    limiter: LimiterDep,
    tasks: BackgroundTasks,
) -> AcceptedResponse:
    limiter.hit(rl.EMAIL_PER_IP, client_ip(request))
    limiter.hit(rl.EMAIL_COOLDOWN, body.email)
    limiter.hit(rl.EMAIL_PER_ACCOUNT, body.email)
    mail = service.resend_verification(db, settings, body.email)
    if mail:
        tasks.add_task(mail_delivery.dispatch, mail, mailer, settings)
    return AcceptedResponse()


@router.post("/login", response_model=SessionResponse, summary="로그인")
def login(
    body: LoginRequest,
    request: Request,
    response: Response,
    db: Db,
    settings: AuthSettings,
    limiter: LimiterDep,
    user_agent: UserAgent = None,
) -> SessionResponse:
    limiter.hit(rl.LOGIN_PER_IP, client_ip(request))
    limiter.hit(rl.LOGIN_PER_ACCOUNT, body.email)
    issued = service.login(db, settings, body.email, body.password, user_agent)
    return _issue(response, db, settings, issued)


@router.post("/refresh", response_model=SessionResponse, summary="세션 갱신")
def refresh(
    request: Request,
    response: Response,
    db: Db,
    settings: AuthSettings,
    limiter: LimiterDep,
    mailer: MailerDep,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
    user_agent: UserAgent = None,
) -> SessionResponse:
    """Rotates the refresh cookie. A reused (already rotated) token revokes the whole session."""
    limiter.hit(rl.REFRESH_PER_IP, client_ip(request))
    try:
        issued = service.refresh(db, settings, refresh_token, user_agent)
    except AuthError as exc:
        if exc.code != "refresh_superseded":
            # The session is gone; drop the cookies, but keep the revocation committed.
            db.commit()
            alert = getattr(exc, "alert_mail", None)
            if alert is not None:  # error responses skip background tasks: hand it off now
                mail_delivery.dispatch(alert, mailer, settings)
            exc.headers = {"Set-Cookie": _expired_cookie_headers(settings)}
        raise
    return _issue(response, db, settings, issued)


def _expired_cookie_headers(settings: AuthSettings) -> str:
    # One header can carry only one cookie; clearing the refresh cookie is what matters here.
    secure = "; Secure" if settings.secure_cookies else ""
    return f"{REFRESH_COOKIE}=; Max-Age=0; Path=/api/v1/auth; HttpOnly; SameSite={settings.cookie_samesite}{secure}"


@router.get("/session", response_model=SessionResponse, summary="현재 세션")
def current_session(user: CurrentUser, db: Db, settings: AuthSettings, response: Response) -> SessionResponse:
    """Who is signed in, plus the CSRF token for this session (e.g. after a page reload)."""
    found = service.session_user(db, user.id)
    if found is None:
        raise AuthError("invalid_token", "계정을 찾을 수 없어요. 다시 로그인해 주세요.")
    account, profile = found
    response.headers["Cache-Control"] = "no-store"
    return SessionResponse(
        user=SessionUser(
            id=account.id,
            email=account.email,
            display_name=profile.display_name,
            email_verified=account.email_verified_at is not None,
        ),
        csrf_token=csrf_token_for(settings, user.session_id),
        access_expires_in=0,
    )


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, summary="로그아웃")
def logout(
    response: Response,
    db: Db,
    settings: AuthSettings,
    refresh_token: Annotated[str | None, Cookie(alias=REFRESH_COOKIE)] = None,
    bearer: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)] = None,
    access_cookie: Annotated[str | None, Depends(cookie_scheme)] = None,
) -> Response:
    """Ends this browser's session. Always succeeds, even when already signed out."""
    family = None
    token = bearer.credentials if bearer else access_cookie
    if token:
        try:
            family = verify_access_token(settings, token).session_id
        except AuthError:
            family = None
    service.logout(db, refresh_token, family)
    out = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_auth_cookies(out, settings)
    return out


@router.post(
    "/forgot-password", response_model=AcceptedResponse, status_code=status.HTTP_202_ACCEPTED, summary="비밀번호 찾기"
)
def forgot_password(
    body: EmailBody,
    request: Request,
    db: Db,
    settings: AuthSettings,
    mailer: MailerDep,
    limiter: LimiterDep,
    tasks: BackgroundTasks,
) -> AcceptedResponse:
    limiter.hit(rl.EMAIL_PER_IP, client_ip(request))
    limiter.hit(rl.EMAIL_COOLDOWN, body.email)
    limiter.hit(rl.EMAIL_PER_ACCOUNT, body.email)
    mail = service.forgot_password(db, settings, body.email)
    if mail:
        tasks.add_task(mail_delivery.dispatch, mail, mailer, settings)
    return AcceptedResponse()


@router.post("/reset-password", status_code=status.HTTP_204_NO_CONTENT, summary="비밀번호 재설정")
def reset_password(
    body: ResetPasswordRequest, db: Db, settings: AuthSettings, mailer: MailerDep, tasks: BackgroundTasks
) -> Response:
    """Sets a new password from the emailed link and signs out every session."""
    mail = service.reset_password(db, body.token, body.password, settings)
    tasks.add_task(mail_delivery.dispatch, mail, mailer, settings)
    out = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_auth_cookies(out, settings)
    return out


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT, summary="비밀번호 변경")
def change_password(
    body: ChangePasswordRequest,
    user: CurrentUser,
    db: Db,
    limiter: LimiterDep,
    settings: SettingsDep,
    mailer: MailerDep,
    tasks: BackgroundTasks,
) -> Response:
    """Keeps this session, signs out the others."""
    limiter.hit(rl.PASSWORD_PER_USER, str(user.id))
    mail = service.change_password(db, user.id, user.session_id, body.current_password, body.new_password)
    tasks.add_task(mail_delivery.dispatch, mail, mailer, settings)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
