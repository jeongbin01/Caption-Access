"""STEP 09 마무리: 실제 SMTP 서버에 로그인만 한 번 시도합니다(메일을 보내지 않음). 비밀번호·주소는 출력하지 않습니다.
    docker cp docs/security/step09/smtp_login_check.py caption-access-api-1:/tmp/ && docker compose exec -T api python /tmp/smtp_login_check.py
"""

import smtplib
import ssl

from app.core.config import get_settings
from app.services.mailer import SmtpTarget

s = get_settings()
t = SmtpTarget.from_settings(s)
print(f"host={t.host} port={t.port} ssl={t.use_ssl} starttls={t.starttls} user_set={bool(s.smtp_user)} "
      f"password_set={bool(t.password)}")
ctx = ssl.create_default_context()
try:
    smtp = smtplib.SMTP_SSL(t.host, t.port, context=ctx, timeout=20) if t.use_ssl else smtplib.SMTP(t.host, t.port, timeout=20)
    with smtp:
        if t.starttls:
            smtp.starttls(context=ctx)
            print("STARTTLS ok, 인증서 검증 ok")
        code, _ = smtp.login(t.user or "", t.password or "")
        print(f"LOGIN ok ({code})")
except smtplib.SMTPAuthenticationError as exc:
    print(f"LOGIN 거부: SMTP {exc.smtp_code}")
except (OSError, smtplib.SMTPException) as exc:
    print(f"연결 실패: {type(exc).__name__}")
