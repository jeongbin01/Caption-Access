"""Account email end-to-end over real HTTP + a real SMTP server (Mailpit), against the TEST database.

    docker compose --profile mailpit up -d mailpit
    DATABASE_URL=<...>/caption_access_test MAIL_PROVIDER=mailpit RATE_LIMIT_ENABLED=false \
        uvicorn app.main:app --port 8002 &
    DATABASE_URL=<...>/caption_access_test python -m tests.e2e_email http://127.0.0.1:8002 http://mailpit:8025

Reads each email from Mailpit's API, follows its link the way the web page does (POST the #token),
and checks single use, expiry, password change and the follow-up notices. Prints PASS/FAIL lines;
tokens and passwords are never printed. Test users are deleted at the end.
"""

import re
import sys
import time
import uuid

import httpx
from sqlalchemy import create_engine, text

from app.core.config import get_settings

PASSWORD = "e2e-pass-12345"
NEW_PASSWORD = "e2e-new-pass-678"


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {name}{f' ({detail})' if detail else ''}")
    if not ok:
        sys.exit(1)


class Inbox:
    def __init__(self, base: str) -> None:
        self.c = httpx.Client(base_url=base, timeout=10)

    def latest(self, to: str, subject_part: str, wait: float = 10) -> dict:
        deadline = time.time() + wait
        while time.time() < deadline:
            items = self.c.get("/api/v1/search", params={"query": f"to:{to}"}).json().get("messages", [])
            for m in items:
                if subject_part in m["Subject"]:
                    return self.c.get(f"/api/v1/message/{m['ID']}").json()
            time.sleep(0.3)
        raise AssertionError(f"no email '{subject_part}' for {to}")


def token_of(msg: dict) -> str:
    match = re.search(r"#token=([A-Za-z0-9_-]+)", msg["Text"])
    assert match, "no token link in the email"
    return match.group(1)


def main(api_base: str, mailpit_base: str) -> None:
    settings = get_settings()
    engine = create_engine(settings.database_url.get_secret_value())
    inbox = Inbox(mailpit_base)
    email = f"e2e-mail-{uuid.uuid4().hex[:8]}@example.com"
    api = httpx.Client(base_url=api_base, timeout=20)
    A = "/api/v1/auth"
    try:
        r = api.post(f"{A}/register", json={"email": email, "password": PASSWORD, "display_name": "<b>E2E</b>",
                                             "terms_version": settings.terms_version,
                                             "privacy_version": settings.privacy_version})  # fmt: skip
        check("register accepted", r.status_code == 202)
        msg = inbox.latest(email, "이메일 주소를 인증")
        check("verification email delivered over SMTP", True, msg["Subject"])
        check("multipart: HTML + plain text", bool(msg["HTML"]) and bool(msg["Text"]))
        check("sender is Caption Access", msg["From"]["Name"] == "Caption Access")
        check(
            "link uses APP_BASE_URL, token after #", f"{settings.app_base_url}/auth/verify-email#token=" in msg["Text"]
        )
        check("user text never injected into HTML", "<b>E2E</b>" not in msg["HTML"])
        check("expiry + not-you + send-only notes", all(s in msg["Text"] for s in ("한 번만", "무시", "발신 전용")))
        first = token_of(msg)

        r = api.post(f"{A}/login", json={"email": email, "password": PASSWORD})
        check(
            "login before verification refused",
            r.status_code == 403 and r.json()["error"]["code"] == "email_not_verified",
        )

        r = api.post(f"{A}/resend-verification", json={"email": email})
        check("resend accepted", r.status_code == 202)
        second = token_of(inbox.latest(email, "다시 보내 드려요"))
        check("resend uses its own template and a new token", second != first)
        check("older link no longer works", api.post(f"{A}/verify-email", json={"token": first}).status_code == 400)
        check("verify via link", api.post(f"{A}/verify-email", json={"token": second}).status_code == 204)
        check("used link can't be reused", api.post(f"{A}/verify-email", json={"token": second}).status_code == 400)
        check(
            "login after verification",
            api.post(f"{A}/login", json={"email": email, "password": PASSWORD}).status_code == 200,
        )

        # Expired link: issue one, then move its expiry into the past (test database only).
        api.post(f"{A}/forgot-password", json={"email": email})
        expired = token_of(inbox.latest(email, "비밀번호 재설정 안내"))
        with engine.begin() as c:
            c.execute(text("update public.auth_tokens set created_at = now() - interval '2 hours', "
                           "expires_at = now() - interval '1 minute' "
                           "where purpose = 'reset_password' and used_at is null and user_id = "
                           "(select id from public.users where email = :e)"), {"e": email})  # fmt: skip
        r = api.post(f"{A}/reset-password", json={"token": expired, "password": NEW_PASSWORD})
        check("expired reset link refused", r.status_code == 400)

        api.post(f"{A}/forgot-password", json={"email": email})
        reset = inbox.latest(email, "비밀번호 재설정 안내")
        check(
            "reset link points at the reset page",
            f"{settings.app_base_url}/reset-password/update#token=" in reset["Text"],
        )
        token = token_of(reset)
        check(
            "password reset via link",
            api.post(f"{A}/reset-password", json={"token": token, "password": NEW_PASSWORD}).status_code == 204,
        )
        check(
            "reset link single use",
            api.post(f"{A}/reset-password", json={"token": token, "password": PASSWORD}).status_code == 400,
        )
        check("password-changed notice sent", bool(inbox.latest(email, "비밀번호가 변경되었어요")))
        check(
            "old password refused",
            api.post(f"{A}/login", json={"email": email, "password": PASSWORD}).status_code == 401,
        )
        r = api.post(f"{A}/login", json={"email": email, "password": NEW_PASSWORD})
        check("new password works", r.status_code == 200)

        csrf = {"X-CSRF-Token": r.json()["csrf_token"]}
        r = api.request("DELETE", "/api/v1/me", json={"confirm_email": email, "password": NEW_PASSWORD}, headers=csrf)
        check("account deleted", r.status_code == 204)
        check("farewell email sent", bool(inbox.latest(email, "회원 탈퇴가 완료")))

        # Unknown address: same answer, no email (no account enumeration).
        ghost = f"ghost-{uuid.uuid4().hex[:6]}@example.com"
        check(
            "unknown address gets the same 202",
            api.post(f"{A}/forgot-password", json={"email": ghost}).status_code == 202,
        )
        time.sleep(1.5)
        none = inbox.c.get("/api/v1/search", params={"query": f"to:{ghost}"}).json().get("messages", [])
        check("and no email is sent to it", none == [])
    finally:
        with engine.begin() as c:
            c.execute(text("delete from public.users where email = :e"), {"e": email})
        print("cleanup: test user removed from the test database")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
