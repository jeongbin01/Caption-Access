"""Checks the email setup and sends one test message (the real HTML template).

    docker compose exec api python -m app.tools.mail_check you@naver.com [--en]

Prints which settings are present (never their values), connects to the configured provider, and
sends through exactly the same code as account emails. Exit code 0 = the SMTP server accepted the
message (delivery to the inbox still has to be checked in the mailbox, including the spam folder).
"""

import sys

from app.core.config import get_settings
from app.services.email_templates import render
from app.services.mailer import MailDeliveryError, SmtpMailer, build_mailer, build_message, sender_address

HINTS = {
    "authentication failed": (
        "아이디/비밀번호를 확인하세요. 네이버: 메일 환경설정의 'POP3/SMTP 사용함' + (2단계 인증 시) 애플리케이션 "
        "비밀번호. Mailjet: SMTP_USER=API Key, SMTP_PASSWORD=Secret Key."
    ),
    "TLS certificate not trusted": "서버 인증서를 신뢰할 수 없어요. SMTP_HOST 주소가 맞는지 확인하세요.",
}


def main(argv: list[str]) -> int:
    targets = [a for a in argv if not a.startswith("--")]
    if len(targets) != 1 or "@" not in targets[0]:
        print("사용법: python -m app.tools.mail_check 받을주소@example.com [--en]")
        return 2
    s = get_settings()
    provider = s.effective_mail_provider
    print(f"환경: {s.app_env}  MAIL_PROVIDER: {provider}")
    if provider == "smtp":
        tls = "SSL(465)" if s.smtp_use_ssl else "STARTTLS" if s.smtp_starttls else "암호화 없음"
        print(f"SMTP_HOST: {s.smtp_host or '(없음)'}  PORT: {s.smtp_port}  보안: {tls}")
        print(
            f"SMTP_USER: {'설정됨' if s.smtp_user else '없음'}  SMTP_PASSWORD: {'설정됨' if s.smtp_password else '없음'}"
        )
    elif provider == "mailpit":
        print(f"개발용 메일함 {s.mailpit_host}:{s.mailpit_port} (실제 메일함이 아니라 http://localhost:8025 에 도착)")
    print(f"보내는 사람: {s.smtp_from_name} <{sender_address(s)}>  링크 기준 주소: {s.app_base_url}")
    print(f"워커 큐 발송: {'켜짐' if s.queue_mail else '꺼짐(API에서 직접 발송)'}")

    mailer = build_mailer(s, strict=True)
    if not isinstance(mailer, SmtpMailer):
        print("SMTP로 보내는 설정이 아니라 발송 테스트를 할 수 없어요.")
        return 1
    page = render(s, "test", "en" if "--en" in argv else "ko")
    msg = build_message(s, targets[0], page.subject, page.text, page.html)
    try:
        mailer.deliver(msg)
    except MailDeliveryError as exc:
        hint = HINTS.get(str(exc)) or (
            "호스트·포트·보안 설정과 네트워크를 확인하세요."
            if exc.transient
            else "서버가 거부했어요. 보내는 주소를 확인하세요."
        )
        print(f"발송 실패: {exc} (일시적 오류: {exc.transient})\n{hint}")
        return 1
    print(f"SMTP 전송 성공: Message-ID {msg['Message-ID']}")
    print("실제 수신 여부는 받은편지함과 스팸함에서 확인하세요.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
