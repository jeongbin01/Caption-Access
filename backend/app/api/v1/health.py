"""Health checks.

- `/health`: liveness. The process is up; no dependencies are touched.
- `/health/ready`: readiness. Actually connects to PostgreSQL and Redis and reports
  each result; returns 503 if any fails (never reports "ok" without checking).
"""

import logging
from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse
from pydantic import BaseModel

from app import __version__
from app.api.deps import SettingsDep
from app.db.session import ping_database
from app.workers.celery_app import ping_redis

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/health", tags=["health"])


class LivenessResponse(BaseModel):
    status: Literal["ok"]
    version: str
    environment: str


class CheckResult(BaseModel):
    status: Literal["ok", "error"]
    message: str | None = None


class ReadinessResponse(BaseModel):
    status: Literal["ok", "error"]
    checks: dict[str, CheckResult]


def get_dependency_checks() -> dict[str, Callable[[], None]]:
    """Overridable in tests."""
    return {"database": ping_database, "redis": ping_redis}


@router.get("", response_model=LivenessResponse, summary="Liveness")
def liveness(settings: SettingsDep) -> LivenessResponse:
    return LivenessResponse(status="ok", version=__version__, environment=settings.app_env)


@router.get(
    "/ready",
    response_model=ReadinessResponse,
    summary="Readiness (DB, Redis)",
    responses={503: {"model": ReadinessResponse}},
)
def readiness(checks: Annotated[dict[str, Callable[[], None]], Depends(get_dependency_checks)]) -> JSONResponse:
    results: dict[str, CheckResult] = {}
    for name, check in checks.items():
        try:
            check()
            results[name] = CheckResult(status="ok")
        except Exception as exc:  # report, don't crash
            logger.warning("Readiness check %s failed: %s", name, type(exc).__name__)
            results[name] = CheckResult(status="error", message=f"{name} 연결 실패")
    healthy = all(r.status == "ok" for r in results.values())
    body = ReadinessResponse(status="ok" if healthy else "error", checks=results)
    return JSONResponse(body.model_dump(), status_code=200 if healthy else 503)
