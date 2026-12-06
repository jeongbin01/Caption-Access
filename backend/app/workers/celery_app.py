"""Celery application (Redis broker): retention maintenance and AI jobs.

Run: `celery -A app.workers.celery_app worker --loglevel=INFO`
(Celery's prefork pool does not run on native Windows; use Docker Compose.)
"""

import logging

from celery import Celery
from celery.signals import after_setup_logger, after_setup_task_logger
from redis import Redis

from app.core.config import get_settings
from app.core.logging import mask_handlers

_settings = get_settings()
_redis_url = _settings.redis_url.get_secret_value()

celery_app = Celery(
    "caption_access", broker=_redis_url, backend=_redis_url, include=["app.workers.tasks", "app.workers.ai_tasks"]
)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    # Re-deliver a task if the worker dies mid-way, and take one task at a time
    # (AI jobs are long; prefetching would starve other workers).
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    result_expires=60 * 60 * 24,
    # Run by the `beat` service (the only scheduler; run exactly one).
    beat_schedule={
        "media-purge-expired": {
            "task": "media.purge_expired",
            "schedule": 60 * 60,
            # If the worker was down, drop stale runs instead of piling them up.
            "options": {"expires": 50 * 60},
        },
        # Requeue (or fail) AI jobs whose worker stopped sending heartbeats.
        "ai-recover-stale": {"task": "ai.recover_stale", "schedule": 5 * 60, "options": {"expires": 4 * 60}},
    },
)


@after_setup_logger.connect
@after_setup_task_logger.connect
def _mask_worker_logs(logger: logging.Logger, **_: object) -> None:
    """Worker and beat logs get the API's masking of emails, tokens and DSN passwords."""
    mask_handlers(logger)


def ping_redis() -> None:
    client = Redis.from_url(_redis_url, socket_connect_timeout=3, socket_timeout=3)
    try:
        client.ping()
    finally:
        client.close()


def redis_client() -> Redis:
    """Short-timeout client for locks and job bookkeeping in tasks."""
    return Redis.from_url(_redis_url, socket_connect_timeout=3, socket_timeout=5)
