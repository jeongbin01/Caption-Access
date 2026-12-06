"""STEP 09-04: real SMTP delivery of the three account emails, through the real API flow.

Runs inside the E2E container against the TEST database. Only the verification, resend and
reset emails leave through SMTP (approved recipient: the SMTP account's own address); any other
email of the flow is kept local. A copy of every message is written to /tmp/step09-smtp so the
links and tokens the recipient got can be checked here. The recipient address is never printed.
"""

import email
import os
import re
import sys
import time
from email import policy
from pathlib import Path

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app.core.config import get_settings
from app.services import mailer as M

S = get_settings()
assert S.database_url.get_secret_value().endswith("_test"), "test database only"
assert S.effective_mail_provider == "smtp", S.effective_mail_provider
TO = os.environ["SMTP_FROM_EMAIL"]
EXTERNAL = {
    "[Caption Access] 이메일 주소를 인증해 주세요",
    "[Caption Access] 인증 메일을 다시 보내 드려요",
    "[Caption Access] 비밀번호 재설정 안내",
}
COPIES = Path("/tmp/step09-smtp")
COPIES.mkdir(exist_ok=True)
log: list[tuple[str, str]] = []
copies: list[bytes] = []
_orig = M.SmtpMailer.deliver


def deliver(self, msg):  # noqa: ANN001
    raw = bytes(msg)
    copies.append(raw)
    (COPIES / f"{len(copies):02d}.eml").write_bytes(raw)
    subject = str(msg["Subject"])
    if subject not in EXTERNAL:
        log.append(("kept-local", subject))
        return
    try:
        _orig(self, msg)
    except M.MailDeliveryError as exc:
        log.append((f"SMTP-FAILED {exc} transient={exc.transient}", subject))
        raise
    log.append(("SMTP-accepted", subject))


M.SmtpMailer.deliver = deliver

from app.main import app  # noqa: E402

engine = create_engine(S.database_url.get_secret_value())
with engine.connect() as c:
    if c.execute(text("select 1 from public.users where lower(email)=lower(:e)"), {"e": TO}).first():
        sys.exit("the recipient already has an account in the test database; aborting")

api = TestClient(app, headers={"Origin": "http://localhost:3100"})
P1, P2 = "smtp-check-pass-1", "smtp-check-pass-2"
res = {}


def token_of(raw: bytes, path: str) -> str:
    m = email.message_from_bytes(raw, policy=policy.default)
    text_body = m.get_body(("plain",)).get_content()
    html_body = m.get_body(("html",)).get_content()
    link = re.search(r"https?://[^ \n\"<>]+#token=[A-Za-z0-9_-]+", text_body).group(0)
    assert link.startswith(f"http://localhost:3100{path}#token="), link.split("#")[0]
    assert link in html_body
    return link.split("#token=")[1]


try:
    res["register"] = api.post("/api/v1/auth/register", json={
        "email": TO, "password": P1, "display_name": "SMTP 점검",
        "terms_version": "2026-11-01", "privacy_version": "2026-11-01"}).status_code
    time.sleep(3)
    res["resend"] = api.post("/api/v1/auth/resend-verification", json={"email": TO}).status_code
    t_first = token_of(copies[0], "/auth/verify-email")
    t_second = token_of(copies[1], "/auth/verify-email")
    res["verify old link"] = api.post("/api/v1/auth/verify-email", json={"token": t_first}).status_code
    res["verify new link"] = api.post("/api/v1/auth/verify-email", json={"token": t_second}).status_code
    res["verify new link again"] = api.post("/api/v1/auth/verify-email", json={"token": t_second}).status_code
    time.sleep(3)
    res["forgot"] = api.post("/api/v1/auth/forgot-password", json={"email": TO}).status_code
    t_reset = token_of(copies[2], "/reset-password/update")
    res["reset"] = api.post("/api/v1/auth/reset-password", json={"token": t_reset, "password": P2}).status_code
    res["reset again"] = api.post("/api/v1/auth/reset-password", json={"token": t_reset, "password": P1}).status_code
    res["login old password"] = api.post("/api/v1/auth/login", json={"email": TO, "password": P1}).status_code
    res["login new password"] = api.post("/api/v1/auth/login", json={"email": TO, "password": P2}).status_code
finally:
    with engine.begin() as c:  # the test account only exists for this check
        res["test account removed"] = c.execute(
            text("delete from public.users where lower(email)=lower(:e)"), {"e": TO}).rowcount

print(f"SMTP host={S.smtp_host} port={S.smtp_port} ssl={S.smtp_use_ssl} starttls={S.smtp_starttls} "
      f"link base={S.app_base_url}")
for k, v in res.items():
    print(f"{k}: {v}")
for status, subject in log:
    print(f"{status}: {subject}")
for i, raw in enumerate(copies[:3]):
    m = email.message_from_bytes(raw, policy=policy.default)
    html_body = m.get_body(("html",)).get_content()
    text_body = m.get_body(("plain",)).get_content()
    print(f"mail {i + 1}: type={m.get_content_type()} from-name={m['From'].addresses[0].display_name!r} "
          f"html={len(html_body)}B text={len(text_body)}B remote-img={bool(re.search(r'<img[^>]+src=.https?:', html_body))} "
          f"viewport={'width=device-width' in html_body} expiry={'동안 한 번만' in text_body} "
          f"not-you={'직접' in text_body and '무시' in text_body}")
