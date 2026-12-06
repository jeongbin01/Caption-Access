"""How account emails leave the API.

Production (MAIL_VIA_WORKER, on by default there): the API hands the email to the Celery worker,
which sends it (SMTP, or Supabase Auth for verification/reset links) and retries temporary failures with backoff (30 s .. 8 min, inside the
shortest link lifetime). If the queue itself is unreachable the API sends directly instead, so a
Redis hiccup never loses a verification email.

Development: sent directly from the API's background task (Mailpit or real SMTP).

The one-time token travels in the task message (Redis, internal network only); it is never
stored as a task result or logged.
"""

import logging

from app.core.config import Settings
from app.services.auth import OutgoingMail
from app.services.mailer import Mailer, SmtpMailer

logger = logging.getLogger("app.mail")

SEND_TASK = "mail.send_auth"


def dispatch(mail: OutgoingMail, mailer: Mailer, settings: Settings) -> None:
    if settings.queue_mail and (isinstance(mailer, SmtpMailer) or mail.via_supabase(settings)):
        try:
            from app.workers.celery_app import celery_app

            celery_app.send_task(SEND_TASK, args=[mail.kind, mail.email, mail.token, mail.locale])
            return
        except Exception as exc:  # broker down: don't lose the email
            logger.warning("Mail queue unavailable (%s); sending directly", type(exc).__name__)
    mail.send(mailer, settings)
