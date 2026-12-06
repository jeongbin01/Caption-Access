"""Background jobs: account email, retention maintenance (here) and AI jobs (app.workers.ai_tasks)."""

import logging

from sqlalchemy.exc import OperationalError

from app.core.config import get_settings
from app.db.session import get_session_factory
from app.services.auth import OutgoingMail
from app.services.mail_delivery import SEND_TASK
from app.services.mailer import MailDeliveryError, build_mailer
from app.services.media import purge_expired
from app.storage import get_storage
from app.workers.celery_app import celery_app, redis_client
from app.workers.locks import single_run

logger = logging.getLogger("app.workers")

PURGE_BATCH = 500
PURGE_MAX_BATCHES = 20  # at most 10,000 files per run; the rest go in the next hourly run
PURGE_LOCK_SECONDS = 50 * 60


@celery_app.task(
    name="media.purge_expired",
    autoretry_for=(OperationalError,),  # database briefly unavailable
    retry_backoff=60,
    retry_jitter=True,
    max_retries=3,
)
def purge_expired_media() -> dict[str, int | bool]:
    """Deletes uploaded files past their retention date (media_assets.expires_at).

    Overlapping runs (a slow run, a manual trigger, a second beat) are skipped by a Redis lock;
    files used by an active AI job are kept until the job ends.
    """
    totals = {"purged": 0, "failed": 0, "protected": 0, "batches": 0}
    with single_run(redis_client(), "media.purge_expired", PURGE_LOCK_SECONDS) as acquired:
        if not acquired:
            logger.warning("media.purge_expired skipped: a previous run is still in progress")
            return {"skipped": True, **totals}
        storage = get_storage()
        factory = get_session_factory()
        for _ in range(PURGE_MAX_BATCHES):
            session = factory()
            try:
                result = purge_expired(session, storage, batch_size=PURGE_BATCH)
                session.commit()
            except Exception:
                session.rollback()
                logger.exception("media.purge_expired batch failed")
                raise
            finally:
                session.close()
            totals["batches"] += 1
            totals["purged"] += result.purged
            totals["failed"] += result.failed
            totals["protected"] = result.protected
            # Stop when the backlog is empty, or when only failing files are left (retried next run).
            if result.purged + result.failed < PURGE_BATCH or result.purged == 0:
                break
    logger.info("media.purge_expired done: %s", totals)
    return {"skipped": False, **totals}


MAIL_MAX_RETRIES = 5  # 30 s, 1, 2, 4, 8 min: all inside the 30-minute reset link lifetime


@celery_app.task(name=SEND_TASK, bind=True, max_retries=MAIL_MAX_RETRIES, acks_late=True, ignore_result=True)
def send_auth_mail(self, kind: str, email: str, token: str | None, locale: str = "ko") -> str:  # noqa: ANN001
    """Sends one account email; temporary SMTP failures are retried, permanent ones logged."""
    settings = get_settings()
    try:
        OutgoingMail(kind, email, token, locale).send(build_mailer(settings, strict=True), settings, strict=True)
    except MailDeliveryError as exc:
        if exc.transient and self.request.retries < MAIL_MAX_RETRIES:
            raise self.retry(exc=exc, countdown=30 * 2**self.request.retries) from exc
        logger.error("Email permanently failed kind=%s: %s", kind, exc)
        return "failed"
    return "sent"
