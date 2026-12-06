"""In-memory stand-in for Supabase Auth (GoTrue) behind an httpx.MockTransport. No network.

Models what the backend relies on: sign-up (placeholder answer for confirmed accounts), recover,
otp, emailed PKCE links (the code only exists once the link is opened), the PKCE token exchange
(single use, verifier must match the challenge, flow type in `amr`) and logout.
"""

import base64
import hashlib
import json
import time
import uuid
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlsplit

import httpx

FAKE_URL = "https://abcdefghijklmnopqrst.supabase.co"
FAKE_KEY = "sb_publishable_TESTONLYxxxxxxxxxxxxxxxx"


def _s256(verifier: str) -> str:
    return base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()


def _jwt(payload: dict) -> str:
    def part(obj: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).rstrip(b"=").decode()

    return f"{part({'alg': 'ES256', 'typ': 'JWT'})}.{part(payload)}.c2ln"


@dataclass
class Email:
    to: str
    flow: str  # email/signup | recovery | magiclink
    challenge: str
    redirect_to: str

    @property
    def rid(self) -> str:
        return parse_qs(urlsplit(self.redirect_to).query)["rid"][0]


@dataclass
class FakeSupabase:
    users: dict[str, dict] = field(default_factory=dict)  # email -> {"id", "confirmed"}
    outbox: list[Email] = field(default_factory=list)
    codes: dict[str, dict] = field(default_factory=dict)  # auth code -> flow
    calls: list[str] = field(default_factory=list)
    logouts: int = 0
    fail: object = None  # "connect" | "timeout" | an HTTP status for every call
    fail_paths: tuple[str, ...] = ()  # limit `fail` to these paths ("" = all)

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self._handle)

    # --- what a person does with the email ---
    def last_email(self, to: str) -> Email:
        return next(m for m in reversed(self.outbox) if m.to == to)

    def open_link(self, mail: Email, method: str | None = None, expired: bool = False) -> str:
        """Opening the Supabase link confirms the address and redirects with a fresh code."""
        self.users.setdefault(mail.to, {"id": str(uuid.uuid4()), "confirmed": False})["confirmed"] = True
        code = str(uuid.uuid4())
        self.codes[code] = {"email": mail.to, "challenge": mail.challenge, "method": method or mail.flow,
                            "used": False, "expired": expired}  # fmt: skip
        return code

    # --- GoTrue endpoints ---
    def _handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/auth/v1")
        self.calls.append(path)
        if self.fail is not None and (not self.fail_paths or path in self.fail_paths):
            if self.fail == "connect":
                raise httpx.ConnectError("refused", request=request)
            if self.fail == "timeout":
                raise httpx.ReadTimeout("slow", request=request)
            return httpx.Response(int(self.fail), json={"error_code": "over_email_send_rate_limit"})
        if request.headers.get("apikey") != FAKE_KEY:
            return httpx.Response(401, json={"message": "Invalid API key"})
        body = json.loads(request.content or b"{}")
        redirect = request.url.params.get("redirect_to", "")
        if path == "/signup":
            email = body["email"]
            user = self.users.get(email)
            if user and user["confirmed"]:  # placeholder user, nothing sent
                return httpx.Response(200, json={"id": str(uuid.uuid4()), "email": email, "identities": []})
            user = self.users.setdefault(email, {"id": str(uuid.uuid4()), "confirmed": False})
            self.outbox.append(Email(email, "email/signup", body["code_challenge"], redirect))
            return httpx.Response(200, json={"id": user["id"], "email": email, "identities": [{"provider": "email"}]})
        if path == "/recover":
            if body["email"] in self.users:
                self.outbox.append(Email(body["email"], "recovery", body["code_challenge"], redirect))
            return httpx.Response(200, json={})
        if path == "/otp":
            if body["email"] not in self.users and body.get("create_user") is False:
                return httpx.Response(422, json={"error_code": "otp_disabled"})
            self.outbox.append(Email(body["email"], "magiclink", body["code_challenge"], redirect))
            return httpx.Response(200, json={})
        if path == "/token":
            flow = self.codes.get(body.get("auth_code", ""))
            if flow is None or flow["used"]:
                return httpx.Response(404, json={"error_code": "flow_state_not_found"})
            if flow["expired"]:
                return httpx.Response(403, json={"error_code": "flow_state_expired"})
            if _s256(body.get("code_verifier", "")) != flow["challenge"]:
                return httpx.Response(403, json={"error_code": "bad_code_verifier"})
            flow["used"] = True
            user = self.users[flow["email"]]
            claims = {"sub": user["id"], "email": flow["email"], "exp": int(time.time()) + 3600,
                      "amr": [{"method": flow["method"], "timestamp": int(time.time())}]}  # fmt: skip
            return httpx.Response(200, json={
                "access_token": _jwt(claims), "refresh_token": "r", "token_type": "bearer",
                "user": {"id": user["id"], "email": flow["email"], "email_confirmed_at": "2026-12-06T00:00:00Z"},
            })  # fmt: skip
        if path == "/logout":
            self.logouts += 1
            return httpx.Response(204)
        return httpx.Response(404, json={"error_code": "not_found"})
