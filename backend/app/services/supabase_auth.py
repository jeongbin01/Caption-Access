"""Verification and password-reset emails sent by an existing Supabase project (AUTH_EMAIL_PROVIDER=supabase).

Supabase only sends the email and proves that the reader owns the address. Accounts, passwords,
sessions and data stay in this backend.

How a link is bound to one request (no new table, no stored Supabase tokens):
1. The backend issues its usual one-time token (`auth_tokens`: purpose, user, expiry, single use)
   and derives a PKCE verifier from it with HMAC(JWT_SECRET_KEY). Supabase only gets the S256
   challenge, plus a redirect back to our page carrying the token (`?rid=`).
2. Supabase emails its own one-time link. Opening it redirects to `...?rid=<token>&code=<code>`.
3. The page posts `rid.code`. Under a row lock on the token, the backend exchanges the code with
   the verifier derived from *that* token, so a code from any other email (another user, another
   request, another purpose) cannot be exchanged. It then checks the Supabase account email, the
   flow type (amr) and expiry, marks the token used, and signs the Supabase session out again.

Ordinary Supabase access tokens are never accepted. A Supabase account gets a random password
that nobody knows; the user's real password never leaves this backend.
"""

import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from dataclasses import dataclass

import httpx

from app.core.config import Settings
from app.services.mailer import MailDeliveryError

logger = logging.getLogger("app.mail")
# httpx logs every request URL at INFO; ours carry the one-time token in redirect_to.
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)

VERIFY_KINDS = ("verify", "verify_resend")
RESET_KINDS = ("reset",)
KINDS = VERIFY_KINDS + RESET_KINDS

VERIFY_PATH = "/auth/verify-email"
RESET_PATH = "/reset-password/update"

# Flow types (amr) Supabase reports for each purpose. A reset link may also be a signup confirmation:
# when the address had no Supabase account yet, the first email it can get is the confirmation.
ALLOWED_METHODS = {
    "verify_email": frozenset({"email/signup", "magiclink", "otp"}),
    "reset_password": frozenset({"recovery", "email/signup"}),
}
_CODE = re.compile(r"^[0-9a-fA-F-]{36}$")  # Supabase auth codes are UUIDs
_RID = re.compile(r"^[A-Za-z0-9_-]{20,64}$")


class SupabaseLinkError(Exception):
    """The emailed Supabase link can't be used (wrong, expired, used, or another flow)."""


class SupabaseUnavailableError(Exception):
    """Supabase could not be reached; the link itself may still be fine."""


def split_link_token(value: str) -> tuple[str, str] | None:
    """`<our token>.<supabase code>` as posted by the page, or None for any other shape."""
    rid, sep, code = value.partition(".")
    if not sep or not _RID.fullmatch(rid) or not _CODE.fullmatch(code):
        return None
    return rid, code


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def pkce_verifier(settings: Settings, rid: str) -> str:
    key = settings.jwt_secret_key.get_secret_value().encode() if settings.jwt_secret_key else b""
    return _b64(hmac.new(key, b"supabase-pkce:" + rid.encode(), hashlib.sha256).digest())  # 43 chars


def pkce_challenge(verifier: str) -> str:
    return _b64(hashlib.sha256(verifier.encode()).digest())


def redirect_url(settings: Settings, kind: str, rid: str) -> str:
    from app.services.email_templates import safe_link  # https/public-host check in production

    return f"{safe_link(settings, VERIFY_PATH if kind in VERIFY_KINDS else RESET_PATH)}?rid={rid}"


class SupabaseAuthClient:
    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None) -> None:
        if not (settings.supabase_url and settings.supabase_publishable_key):
            raise RuntimeError("SUPABASE_URL and SUPABASE_PUBLISHABLE_KEY are required")
        self._s = settings
        self._http = httpx.Client(
            base_url=f"{settings.supabase_url}/auth/v1",
            headers={"apikey": settings.supabase_publishable_key.get_secret_value()},
            timeout=httpx.Timeout(settings.smtp_timeout_seconds, connect=5),
            transport=transport,
            follow_redirects=False,
        )

    def close(self) -> None:
        self._http.close()

    def _post(self, path: str, body: dict, params: dict | None = None, bearer: str | None = None) -> httpx.Response:
        headers = {"Authorization": f"Bearer {bearer}"} if bearer else None
        try:
            return self._http.post(path, json=body, params=params, headers=headers)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:  # nothing reached Supabase
            raise MailDeliveryError(f"supabase unreachable ({type(exc).__name__})", transient=True) from exc
        except httpx.HTTPError as exc:  # may have been processed (and an email sent): no automatic retry
            raise MailDeliveryError(f"supabase no answer ({type(exc).__name__})", transient=False) from exc

    @staticmethod
    def _check(res: httpx.Response, step: str) -> dict:
        if res.status_code == 429:
            # Project-wide email limit (2/hour on the built-in service) or the 60 s per-address window.
            raise MailDeliveryError(f"supabase rate limited ({step})", transient=False)
        if res.status_code >= 500:
            raise MailDeliveryError(f"supabase {res.status_code} ({step})", transient=True)
        if res.status_code >= 400:
            code = _error_code(res)
            raise MailDeliveryError(f"supabase {res.status_code} {code} ({step})", transient=False)
        try:
            data = res.json()
        except ValueError:
            data = {}
        return data if isinstance(data, dict) else {}

    # --- sending ---
    def send_link(self, kind: str, email: str, rid: str) -> str:
        """Asks Supabase to email the link for `kind`. Returns which Supabase email was triggered."""
        challenge = pkce_challenge(pkce_verifier(self._s, rid))
        pkce = {"code_challenge": challenge, "code_challenge_method": "s256"}
        params = {"redirect_to": redirect_url(self._s, kind, rid)}
        # Sign-up first: creates the Supabase account on first use (random password) and sends the
        # confirmation. For an already confirmed account Supabase sends nothing and answers with a
        # placeholder user without identities.
        password = secrets.token_urlsafe(24) + "aA1!"
        data = self._check(self._post("/signup", {"email": email, "password": password, **pkce}, params), "signup")
        user = data.get("user") if isinstance(data.get("user"), dict) else data
        if user.get("identities"):
            return "signup"
        if kind in RESET_KINDS:
            self._check(self._post("/recover", {"email": email, **pkce}, params), "recover")
            return "recovery"
        self._check(self._post("/otp", {"email": email, "create_user": False, **pkce}, params), "otp")
        return "magiclink"

    # --- confirming ---
    def confirm(self, rid: str, code: str, purpose: str, expected_email: str) -> None:
        """Exchanges the emailed code for this request and checks it. Raises SupabaseLinkError."""
        body = {"auth_code": code, "code_verifier": pkce_verifier(self._s, rid)}
        try:
            res = self._http.post("/token", params={"grant_type": "pkce"}, json=body)
        except httpx.HTTPError as exc:
            raise SupabaseUnavailableError(type(exc).__name__) from exc
        if res.status_code >= 500 or res.status_code == 429:
            raise SupabaseUnavailableError(f"status {res.status_code}")
        if res.status_code != 200:
            raise SupabaseLinkError(f"exchange refused {res.status_code} {_error_code(res)}")
        try:
            data = res.json()
        except ValueError as exc:
            raise SupabaseLinkError("exchange answer unreadable") from exc
        access = data.get("access_token") if isinstance(data, dict) else None
        if not isinstance(access, str):
            raise SupabaseLinkError("exchange answer without session")
        try:
            claims = _claims(access)
            user = data.get("user") or {}
            email = str(user.get("email") or "").strip().lower()
            methods = {m.get("method") for m in claims.get("amr") or [] if isinstance(m, dict)}
            if not email or email != expected_email.strip().lower() or str(claims.get("email", "")).lower() != email:
                raise SupabaseLinkError("link belongs to another address")
            if not user.get("email_confirmed_at"):
                raise SupabaseLinkError("address not confirmed by Supabase")
            if not methods & ALLOWED_METHODS[purpose]:
                raise SupabaseLinkError(f"flow {sorted(methods)} is not a {purpose} link")
            if int(claims.get("exp", 0)) <= time.time():
                raise SupabaseLinkError("session already expired")
        finally:
            self._sign_out(access)

    def _sign_out(self, access_token: str) -> None:
        """Ends the short Supabase session the exchange created; nothing of it is kept or returned."""
        try:
            self._http.post("/logout", params={"scope": "global"}, headers={"Authorization": f"Bearer {access_token}"})
        except httpx.HTTPError as exc:
            logger.warning("Supabase sign-out after link check failed (%s)", type(exc).__name__)


def _claims(jwt: str) -> dict:
    """Payload of the token Supabase just returned to us over verified TLS (not from the browser)."""
    try:
        payload = jwt.split(".")[1]
        data = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    except (IndexError, ValueError) as exc:
        raise SupabaseLinkError("unreadable session token") from exc
    return data if isinstance(data, dict) else {}


def _error_code(res: httpx.Response) -> str:
    try:
        data = res.json()
    except ValueError:
        return "-"
    if not isinstance(data, dict):
        return "-"
    return str(data.get("error_code") or data.get("code") or data.get("error") or "-")[:40]


@dataclass
class _Factory:
    """Swappable in tests (a MockTransport); never reaches the network there."""

    transport: httpx.BaseTransport | None = None

    def __call__(self, settings: Settings) -> SupabaseAuthClient:
        return SupabaseAuthClient(settings, self.transport)


client_factory = _Factory()
