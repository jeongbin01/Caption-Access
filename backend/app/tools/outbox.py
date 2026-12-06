"""Development helper: prints the links in the newest email of the dev mail outbox.

    docker compose exec api python -m app.tools.outbox

Mail bodies are base64-encoded, so grepping the .eml file finds nothing. Refuses to run in
production (there, mail goes out over SMTP and links must not be printed).
"""

import email
import re
import sys
from email import policy
from pathlib import Path

from app.core.config import get_settings


def main() -> int:
    settings = get_settings()
    if settings.is_production or not settings.mail_outbox_dir:
        print("메일 보관함(MAIL_OUTBOX_DIR)이 설정된 개발 환경에서만 쓸 수 있어요.")
        return 1
    files = sorted(Path(settings.mail_outbox_dir).glob("*.eml"), key=lambda p: p.stat().st_mtime)
    if not files:
        print("보관함에 메일이 없어요.")
        return 1
    msg = email.message_from_bytes(files[-1].read_bytes(), policy=policy.default)
    print(f"제목: {msg['subject']}  받는 사람: {msg['to']}")
    for part in msg.walk():
        if part.get_content_type() == "text/plain":
            for url in dict.fromkeys(re.findall(r"https?://[^\s\"<>]+", part.get_content())):
                print(url)
    return 0


if __name__ == "__main__":
    sys.exit(main())
