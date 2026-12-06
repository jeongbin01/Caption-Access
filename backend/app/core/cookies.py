"""Auth cookies and CSRF.

Cookies (all HttpOnly, SameSite=Lax by default, Secure in production):
- `ca_access`  access JWT, path "/", lives as long as the token.
- `ca_refresh` refresh token, path "/api/v1/auth" so it only reaches the auth endpoints.

CSRF: cookie-authenticated POST/PUT/PATCH/DELETE must send `X-CSRF-Token`. The token is an
HMAC of the session family id (stateless, stable for the session), handed to the page by
/auth/login, /auth/refresh and /auth/session. Cross-site pages can't read those responses
(CORS), so they can't forge the header. `OriginCheckMiddleware` additionally rejects unsafe
requests whose Origin isn't an allowed frontend.
"""

import base64
import hashlib
import hmac
import uuid

from fastapi import Response
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.config import Settings
from app.core.errors import error_body

ACCESS_COOKIE = "ca_access"
REFRESH_COOKIE = "ca_refresh"
REFRESH_PATH = "/api/v1/auth"
CSRF_HEADER = "X-CSRF-Token"
UNSAFE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}


def csrf_token_for(settings: Settings, family_id: uuid.UUID) -> str:
    key = settings.jwt_secret_key.get_secret_value().encode() if settings.jwt_secret_key else b""
    mac = hmac.new(key, b"csrf:" + family_id.bytes, hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode()


def set_auth_cookies(
    response: Response, settings: Settings, access: str, access_ttl: int, refresh: str, refresh_ttl: int
) -> None:
    common = {"httponly": True, "secure": settings.secure_cookies, "samesite": settings.cookie_samesite}
    response.set_cookie(ACCESS_COOKIE, access, max_age=access_ttl, path="/", **common)  # type: ignore[arg-type]
    response.set_cookie(REFRESH_COOKIE, refresh, max_age=refresh_ttl, path=REFRESH_PATH, **common)  # type: ignore[arg-type]


def clear_auth_cookies(response: Response, settings: Settings) -> None:
    common = {"httponly": True, "secure": settings.secure_cookies, "samesite": settings.cookie_samesite}
    response.delete_cookie(ACCESS_COOKIE, path="/", **common)  # type: ignore[arg-type]
    response.delete_cookie(REFRESH_COOKIE, path=REFRESH_PATH, **common)  # type: ignore[arg-type]


class OriginCheckMiddleware:
    """Rejects state-changing API requests sent from a page that isn't an allowed origin.

    Requests without an Origin header (curl, server-to-server) pass; browsers always send it
    on cross-origin fetches. The API's own origin (Swagger UI) is allowed too.
    """

    def __init__(self, app: ASGIApp, allowed_origins: list[str]) -> None:
        self.app = app
        self.allowed = {o.rstrip("/") for o in allowed_origins}

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and scope["method"] in UNSAFE_METHODS and scope["path"].startswith("/api/"):
            headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope.get("headers", [])}
            origin = headers.get("origin")
            own = f"{scope.get('scheme', 'http')}://{headers.get('host', '')}"
            if origin and origin != "null" and origin.rstrip("/") not in self.allowed and origin != own:
                await _reject(send)
                return
            if origin == "null":
                await _reject(send)
                return
        await self.app(scope, receive, send)


async def _reject(send: Send) -> None:
    import json

    body = json.dumps(error_body("forbidden_origin", "허용되지 않은 출처의 요청이에요."), ensure_ascii=False).encode()
    await send(
        {
            "type": "http.response.start",
            "status": 403,
            "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
        }
    )
    await send({"type": "http.response.body", "body": body})
