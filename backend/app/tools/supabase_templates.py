"""Writes the Korean Caption Access email templates for the Supabase dashboard (AUTH_EMAIL_PROVIDER=supabase).

    docker compose exec api python -m app.tools.supabase_templates /app/out

Same layout and wording as our own emails (email_templates.render_copy). The button keeps Supabase's
`{{ .ConfirmationURL }}`, so the PKCE link check is unchanged. Paste each file into
Authentication > Emails > Templates (the subject goes in the Subject field).

Lifetimes: the shorter of Supabase's link lifetime (Email OTP Expiration, default 1 hour) and ours
(verification 24 h, reset 30 min) applies, so the text says 1 hour / 30 minutes.
"""

import sys
from dataclasses import replace
from pathlib import Path

from app.core.config import Settings
from app.services.email_templates import _copies, render_copy

LINK = "{{ .ConfirmationURL }}"


def templates(settings: Settings) -> dict[str, tuple[str, str]]:
    """Supabase template name -> (subject, html)."""
    ko = _copies("ko", settings)
    minutes = min(60, settings.password_reset_expire_minutes)
    confirm = replace(
        ko["verify"],
        subject="[Caption Access] 이메일 주소를 확인해 주세요",
        heading="이메일 주소 확인",
        paragraphs=(
            "Caption Access 요청을 계속하려면 이메일 주소 확인이 필요해요.",
            "아래 버튼을 누르면 가입 인증 또는 요청하신 비밀번호 재설정을 이어서 진행해요.",
        ),
        button="이메일 주소 확인하기",
        expiry="이 링크는 1시간 동안 한 번만 사용할 수 있어요.",
        not_you="직접 요청하지 않았다면 이 메일을 무시해 주세요. 계정에는 아무 변화도 없어요.",
    )
    magic = replace(
        ko["verify_resend"],
        subject="[Caption Access] 이메일 인증 링크예요",
        heading="이메일 인증",
        paragraphs=("요청하신 Caption Access 이메일 인증 링크예요.", "아래 버튼을 눌러 인증을 마쳐 주세요."),
        expiry="이 링크는 1시간 동안 한 번만 사용할 수 있어요. 이전에 받은 링크는 사용할 수 없어요.",
    )
    reset = replace(ko["reset"], expiry=f"이 링크는 {minutes}분 동안 한 번만 사용할 수 있어요.")
    out = {}
    for name, copy in (("confirm-signup", confirm), ("magic-link", magic), ("reset-password", reset)):
        out[name] = (copy.subject, render_copy(copy, "ko", LINK).html)
    return out


def main(argv: list[str]) -> int:
    target = Path(argv[0] if argv else "supabase-templates")
    target.mkdir(parents=True, exist_ok=True)
    s = Settings(app_env="development")  # type: ignore[call-arg]
    for name, (subject, page) in templates(s).items():
        (target / f"{name}.html").write_text(page, encoding="utf-8")
        (target / f"{name}.subject.txt").write_text(subject + "\n", encoding="utf-8")
        print(f"{name}: {subject}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
