"""Account email templates: Korean by default, English supported, plain text + responsive HTML.

Design follows the app: brand violet (#6d4fe0) on a light card, the "Caption Access" wordmark with
a CC badge drawn in HTML (no remote images, so nothing is blocked or tracked), table layout and
inline styles for mail clients, 600px max width, full-width button on phones.

Security:
- Every dynamic value is HTML-escaped; only fixed template text contains markup.
- Links are built only from APP_BASE_URL (server setting), never from the request's Host header.
- In production a link must be https and must not point at localhost (checked again here).
"""

import html
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit

from app.core.config import Settings

BRAND = "#6d4fe0"
BRAND_DARK = "#532cbe"
TEXT = "#1a1a22"
MUTED = "#55555f"  # 7:1 on white
BORDER = "#e4e2ef"
PAGE_BG = "#f4f3fb"

KINDS = (
    "verify",
    "verify_resend",
    "reset",
    "password_changed",
    "account_deleted",
    "security_alert",
    "already_registered",
    "test",
)


class UnsafeLinkError(RuntimeError):
    """A production email would have contained a non-https or localhost link."""


@dataclass(frozen=True)
class Rendered:
    subject: str
    text: str
    html: str


@dataclass(frozen=True)
class Copy:
    subject: str
    preheader: str
    heading: str
    paragraphs: tuple[str, ...]
    button: str | None = None
    path: str | None = None  # app path for the button
    uses_token: bool = False
    expiry: str | None = None
    not_you: str | None = None


def _copies(locale: str, s: Settings) -> dict[str, Copy]:
    hours = s.email_verification_expire_hours
    minutes = s.password_reset_expire_minutes
    if locale == "en":
        return {
            "verify": Copy(
                "[Caption Access] Confirm your email address", "Confirm your email to finish signing up.",
                "Confirm your email", ("Thanks for signing up for Caption Access.",
                "Select the button below to confirm your email address and finish creating your account."),
                "Confirm email", "/auth/verify-email", True, f"This link works once and expires in {hours} hours.",
                "If you didn't sign up, ignore this email. The account can't be used without confirmation."),
            "verify_resend": Copy(
                "[Caption Access] Here is your new confirmation link", "Your new email confirmation link.",
                "New confirmation link", ("You asked for a new confirmation email.",
                "Links sent earlier no longer work. Use the button below."),
                "Confirm email", "/auth/verify-email", True, f"This link works once and expires in {hours} hours.",
                "If you didn't ask for this, you can ignore this email."),
            "reset": Copy(
                "[Caption Access] Reset your password", "Set a new password for your account.",
                "Reset your password", ("We received a request to reset the password for your Caption Access account.",),
                "Set a new password", "/reset-password/update", True,
                f"This link works once and expires in {minutes} minutes.",
                "If you didn't ask for this, ignore this email. Your password stays the same."),
            "password_changed": Copy(
                "[Caption Access] Your password was changed", "Your Caption Access password was just changed.",
                "Your password was changed", ("The password for your Caption Access account was changed.",
                "Other signed-in devices were signed out for your safety."),
                "Reset password", "/reset-password", False, None,
                "If you didn't do this, reset your password right away."),
            "account_deleted": Copy(
                "[Caption Access] Your account was deleted", "Your Caption Access account has been deleted.",
                "Your account was deleted", ("Your Caption Access account and its projects, captions and uploaded "
                "files have been deleted.", "Thank you for using Caption Access. You're welcome back any time."),
                None, None, False, None, "If you didn't request this, contact us by replying through our website."),
            "security_alert": Copy(
                "[Caption Access] Security alert: you were signed out", "We signed out a session that looked unsafe.",
                "We signed you out to protect your account", ("A sign-in session for your account was used in a way that "
                "suggests the session may have been copied, so we signed it out.",
                "If this wasn't you, reset your password."), "Reset password", "/reset-password", False, None,
                "If you just signed in on another device, you can ignore this email."),
            "already_registered": Copy(
                "[Caption Access] You already have an account", "Someone tried to sign up with this email.",
                "You already have an account", ("Someone tried to sign up with this email address, "
                "but an account already exists.", "Sign in, or reset your password if you forgot it."),
                "Sign in", "/login", False, None, "If this wasn't you, you can ignore this email."),
            "test": Copy(
                "[Caption Access] Email delivery check", "Email delivery is working.", "Email delivery check",
                ("This message confirms that Caption Access can send email.",), None, None),
        }  # fmt: skip
    return {
        "verify": Copy(
            "[Caption Access] 이메일 주소를 인증해 주세요", "버튼을 눌러 가입을 마쳐 주세요.", "이메일 인증",
            ("Caption Access에 가입해 주셔서 감사합니다.", "아래 버튼을 눌러 이메일 주소를 인증하면 가입이 완료돼요."),
            "이메일 인증하기", "/auth/verify-email", True, f"이 링크는 {hours}시간 동안 한 번만 사용할 수 있어요.",
            "직접 가입하지 않았다면 이 메일을 무시해 주세요. 인증하지 않은 계정은 사용할 수 없어요."),
        "verify_resend": Copy(
            "[Caption Access] 인증 메일을 다시 보내 드려요", "새 인증 링크예요.", "인증 링크를 다시 보내 드려요",
            ("요청하신 인증 메일을 다시 보내 드려요.", "이전에 받은 인증 링크는 더 이상 사용할 수 없어요. 아래 버튼을 이용해 주세요."),
            "이메일 인증하기", "/auth/verify-email", True, f"이 링크는 {hours}시간 동안 한 번만 사용할 수 있어요.",
            "직접 요청하지 않았다면 이 메일을 무시해 주세요."),
        "reset": Copy(
            "[Caption Access] 비밀번호 재설정 안내", "새 비밀번호를 정해 주세요.", "비밀번호 재설정",
            ("Caption Access 계정의 비밀번호 재설정 요청을 받았어요.", "아래 버튼을 눌러 새 비밀번호를 정해 주세요."),
            "비밀번호 재설정하기", "/reset-password/update", True,
            f"이 링크는 {minutes}분 동안 한 번만 사용할 수 있어요.",
            "직접 요청하지 않았다면 이 메일을 무시해 주세요. 비밀번호는 바뀌지 않아요."),
        "password_changed": Copy(
            "[Caption Access] 비밀번호가 변경되었어요", "계정 비밀번호가 방금 변경되었어요.", "비밀번호가 변경되었어요",
            ("Caption Access 계정의 비밀번호가 변경되었어요.", "안전을 위해 다른 기기의 로그인은 모두 해제했어요."),
            "비밀번호 재설정하기", "/reset-password", False, None,
            "본인이 변경하지 않았다면 지금 바로 비밀번호를 재설정해 주세요."),
        "account_deleted": Copy(
            "[Caption Access] 회원 탈퇴가 완료되었어요", "계정이 삭제되었어요.", "회원 탈퇴가 완료되었어요",
            ("Caption Access 계정과 프로젝트, 자막, 업로드한 파일을 모두 삭제했어요.",
             "그동안 이용해 주셔서 감사합니다. 언제든 다시 찾아 주세요."),
            None, None, False, None, "본인이 요청하지 않았다면 웹사이트를 통해 문의해 주세요."),
        "security_alert": Copy(
            "[Caption Access] 보안 알림: 로그인 세션을 해제했어요", "안전하지 않아 보이는 세션을 로그아웃했어요.",
            "계정 보호를 위해 로그아웃했어요",
            ("로그인 세션이 복사되어 사용된 것으로 보이는 기록이 있어 해당 세션을 해제했어요.",
             "본인이 아니라면 비밀번호를 재설정해 주세요."),
            "비밀번호 재설정하기", "/reset-password", False, None,
            "방금 다른 기기에서 로그인했다면 이 메일은 무시해도 돼요."),
        "already_registered": Copy(
            "[Caption Access] 이미 가입된 이메일이에요", "이 이메일로 가입 시도가 있었어요.", "이미 가입된 계정이 있어요",
            ("이 이메일 주소로 가입을 시도했지만 이미 계정이 있어요.", "로그인하거나, 비밀번호가 기억나지 않으면 재설정해 주세요."),
            "로그인하기", "/login", False, None, "직접 시도하지 않았다면 이 메일을 무시해 주세요."),
        "test": Copy(
            "[Caption Access] 메일 발송 확인", "메일 발송이 정상이에요.", "메일 발송 확인",
            ("Caption Access 메일 발송 설정을 확인하는 메일이에요.", "이 메일이 보이면 가입 인증 메일도 정상적으로 도착해요."),
            None, None),
    }  # fmt: skip


_FOOTER = {
    "ko": (
        "이 메일은 발신 전용이에요. 회신하셔도 답변을 받을 수 없어요.",
        "Caption Access 계정 안내를 위해 보낸 메일입니다.",
    ),
    "en": (
        "This is a send-only address; replies aren't read.",
        "You received this email about your Caption Access account.",
    ),
}
_FALLBACK = {"ko": "버튼이 동작하지 않으면 아래 주소를 브라우저에 붙여 넣으세요.", "en": "If the button doesn't work, paste this address into your browser."}  # fmt: skip


def safe_link(settings: Settings, path: str, token: str | None = None) -> str:
    """Absolute link from APP_BASE_URL only. Tokens go after `#` (never sent to servers or in Referer)."""
    base = settings.app_base_url
    host = (urlsplit(base).hostname or "").lower()
    if settings.is_production and (not base.startswith("https://") or host in ("localhost", "127.0.0.1", "::1")):
        raise UnsafeLinkError("production email links must use https and a public host")
    return f"{base}{path}" + (f"#token={token}" if token else "")


def render(settings: Settings, kind: str, locale: str = "ko", token: str | None = None) -> Rendered:
    lang = "en" if locale.lower().startswith("en") else "ko"
    copy = _copies(lang, settings)[kind]
    if copy.uses_token and not token:
        raise ValueError(f"{kind} email needs a token")
    link = safe_link(settings, copy.path, token if copy.uses_token else None) if copy.path else None
    return render_copy(copy, lang, link)


def render_copy(copy: Copy, lang: str, link: str | None) -> Rendered:
    """The shared layout. `link` is used as given (also a template variable such as Supabase's
    `{{ .ConfirmationURL }}`, see app.tools.supabase_templates)."""
    footer, reason = _FOOTER[lang]
    year = datetime.now(UTC).year

    text_lines = [copy.heading, "", *copy.paragraphs, ""]
    if link:
        text_lines += [f"{copy.button}: {link}", ""]
    for line in (copy.expiry, copy.not_you):
        if line:
            text_lines.append(line)
    text_lines += ["", "—", footer, reason, f"© {year} Caption Access"]

    e = html.escape
    paragraphs = "".join(
        f'<p style="margin:0 0 14px;font-size:16px;line-height:1.65;color:{TEXT}">{e(p)}</p>' for p in copy.paragraphs
    )
    button = ""
    if link and copy.button:
        href = e(link, quote=True)
        button = (
            '<table role="presentation" cellpadding="0" cellspacing="0" border="0" class="btn-table" '
            'style="margin:26px 0 8px">'
            f'<tr><td align="center" bgcolor="{BRAND}" style="border-radius:10px">'
            f'<a href="{href}" target="_blank" rel="noopener" class="btn" style="display:inline-block;padding:14px 28px;'
            "font-size:16px;font-weight:700;line-height:1.2;color:#ffffff;text-decoration:none;border-radius:10px;"
            f'background:{BRAND};border:1px solid {BRAND_DARK}">{e(copy.button)}</a></td></tr></table>'
            f'<p style="margin:14px 0 4px;font-size:13px;line-height:1.6;color:{MUTED}">{e(_FALLBACK[lang])}</p>'
            f'<p style="margin:0 0 16px;font-size:13px;line-height:1.6;word-break:break-all">'
            f'<a href="{href}" style="color:{BRAND_DARK};text-decoration:underline">{e(link)}</a></p>'
        )
    notes = "".join(
        f'<p style="margin:0 0 10px;font-size:14px;line-height:1.6;color:{MUTED}">{e(line)}</p>'
        for line in (copy.expiry, copy.not_you)
        if line
    )
    if notes:
        notes = f'<div style="margin-top:18px;padding-top:18px;border-top:1px solid {BORDER}">{notes}</div>'

    page = f"""<!doctype html>
<html lang="{lang}" xmlns="http://www.w3.org/1999/xhtml">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="x-apple-disable-message-reformatting">
<meta name="color-scheme" content="light">
<title>{e(copy.subject)}</title>
<style>
  @media (max-width: 620px) {{
    .container {{ width: 100% !important; }}
    .card {{ padding: 26px 20px !important; border-radius: 0 !important; }}
    .btn-table {{ width: 100% !important; }}
    .btn {{ display: block !important; text-align: center !important; }}
  }}
</style>
</head>
<body style="margin:0;padding:0;background:{PAGE_BG};-webkit-text-size-adjust:100%">
<div style="display:none;max-height:0;overflow:hidden;opacity:0;color:transparent">{e(copy.preheader)}</div>
<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background:{PAGE_BG}">
<tr><td align="center" style="padding:28px 12px">
<table role="presentation" class="container" width="600" cellpadding="0" cellspacing="0" border="0" style="width:600px;max-width:600px">
<tr><td style="padding:0 4px 18px">
  <table role="presentation" cellpadding="0" cellspacing="0" border="0"><tr>
    <td bgcolor="{BRAND}" width="34" height="34" align="center" style="width:34px;height:34px;border-radius:9px;color:#ffffff;font:700 13px/34px Arial,sans-serif" aria-hidden="true">CC</td>
    <td style="padding-left:10px;font:16px/1.2 -apple-system,'Segoe UI','Malgun Gothic','Apple SD Gothic Neo',Arial,sans-serif;color:{TEXT}">Caption <strong>Access</strong></td>
  </tr></table>
</td></tr>
<tr><td class="card" style="background:#ffffff;border:1px solid {BORDER};border-radius:14px;padding:36px 36px 28px;font-family:-apple-system,'Segoe UI','Malgun Gothic','Apple SD Gothic Neo',Arial,sans-serif">
  <h1 style="margin:0 0 18px;font-size:22px;line-height:1.35;font-weight:700;color:{TEXT}">{e(copy.heading)}</h1>
  {paragraphs}{button}{notes}
</td></tr>
<tr><td style="padding:20px 8px 0;font-family:-apple-system,'Segoe UI','Malgun Gothic',Arial,sans-serif;font-size:12px;line-height:1.7;color:{MUTED};text-align:center">
  {e(footer)}<br>{e(reason)}<br>© {year} Caption Access
</td></tr>
</table>
</td></tr>
</table>
</body>
</html>"""
    return Rendered(copy.subject, "\n".join(text_lines), page)
