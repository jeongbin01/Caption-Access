"""How the API hands AI jobs to the worker. A dependency so tests can replace it."""

import uuid
from typing import Protocol


class JobQueue(Protocol):
    def enqueue(self, job_id: uuid.UUID) -> str:
        """Returns the task id. Raises on broker failure."""
        ...

    def revoke(self, task_id: str) -> None: ...


class CeleryJobQueue:
    def enqueue(self, job_id: uuid.UUID) -> str:
        from app.workers.celery_app import celery_app

        return celery_app.send_task("ai.process_job", args=[str(job_id)]).id

    def revoke(self, task_id: str) -> None:
        from app.workers.celery_app import celery_app

        # Not started yet -> skipped by the worker; running -> stops at its next progress report.
        celery_app.control.revoke(task_id)


def get_job_queue() -> JobQueue:
    return CeleryJobQueue()
