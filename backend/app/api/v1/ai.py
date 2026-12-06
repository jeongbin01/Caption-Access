"""AI caption jobs: service status, request, list, cancel, retry, monthly usage.

GET /ai/status reports available=true only when the configured provider's model files are
installed; otherwise job requests answer 503 "ai_unavailable". Nothing here produces placeholder
results. GET /ai/jobs/{id}/result returns the proposal for review (never applied automatically).
"""

import logging
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from app.ai.diarization import DiarizationProvider
from app.ai.music import MusicDetector
from app.ai.providers import (
    TranscriptionProvider,
    get_diarizer,
    get_music_detector,
    get_provider,
    get_sound_detector,
    ready_features,
)
from app.ai.sound_events import AudioEventProvider
from app.api.deps import CurrentUser, Db, SettingsDep, UserDb
from app.core.errors import AppError, ErrorResponse
from app.schemas.ai import (
    AiFeatureStatus,
    AiJobCreate,
    AiJobList,
    AiJobOut,
    AiJobResultOut,
    AiResultDecisions,
    AiServiceStatus,
    AiUsageOut,
)
from app.services import ai_jobs as service
from app.services import usage
from app.workers.queue import JobQueue, get_job_queue

logger = logging.getLogger("app.ai")

router = APIRouter(
    tags=["ai"],
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)

ALL_FEATURES = (
    "transcription", "diarization", "sound-description", "music-description", "translation", "correction", "sync"
)  # fmt: skip


def provider_dep(settings: SettingsDep) -> TranscriptionProvider:
    return get_provider(settings)


def diarizer_dep(settings: SettingsDep) -> DiarizationProvider:
    return get_diarizer(settings)


def sound_dep(settings: SettingsDep) -> AudioEventProvider:
    return get_sound_detector(settings)


def music_dep(settings: SettingsDep) -> MusicDetector:
    return get_music_detector(settings)


ProviderDep = Annotated[TranscriptionProvider, Depends(provider_dep)]
DiarizerDep = Annotated[DiarizationProvider, Depends(diarizer_dep)]
SoundDep = Annotated[AudioEventProvider, Depends(sound_dep)]
MusicDep = Annotated[MusicDetector, Depends(music_dep)]
QueueDep = Annotated[JobQueue, Depends(get_job_queue)]


@router.get("/ai/status", response_model=AiServiceStatus, summary="AI 서비스 준비 상태")
def ai_status(
    user: CurrentUser,  # noqa: ARG001
    settings: SettingsDep,
    provider: ProviderDep,
    diarizer: DiarizerDep,
    sound: SoundDep,
    music: MusicDep,
) -> AiServiceStatus:
    available = provider.available()
    ready = ready_features(provider, diarizer, sound, music)
    return AiServiceStatus(
        available=available,
        provider=provider.name if available else None,
        features=[AiFeatureStatus(id=f, ready=f in ready) for f in ALL_FEATURES],  # type: ignore[arg-type]
        max_media_seconds=settings.ai_max_media_seconds,
    )


def _enqueue(db: Db, queue: JobQueue, job_id: uuid.UUID) -> None:
    try:
        task_id = queue.enqueue(job_id)
    except Exception as exc:
        logger.error("Could not enqueue AI job id=%s: %s", job_id, type(exc).__name__)
        service.mark_enqueue_failed(db, job_id)
        db.commit()
        raise AppError(
            503, "queue_unavailable", "작업 대기열에 연결하지 못했어요. 잠시 후 다시 시도해 주세요."
        ) from exc
    service.set_task_id(db, job_id, task_id)
    db.commit()


@router.post(
    "/projects/{project_id}/ai/jobs",
    response_model=AiJobOut,
    status_code=status.HTTP_201_CREATED,
    summary="AI 작업 요청",
    description="프로젝트에 올린 파일로 AI 작업을 요청합니다. 같은 `idempotency_key`로 다시 보내면 기존 작업을 돌려줍니다(200).",
    responses={409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
def create_job(
    project_id: uuid.UUID,
    body: AiJobCreate,
    response: Response,
    user: CurrentUser,
    db: Db,
    settings: SettingsDep,
    provider: ProviderDep,
    diarizer: DiarizerDep,
    sound: SoundDep,
    music: MusicDep,
    queue: QueueDep,
) -> AiJobOut:
    job, created = service.create_job(
        db, settings, provider, user.id, project_id, body.media_id, list(body.features), body.source_language,
        body.target_languages, body.idempotency_key, diarizer, sound, music,
    )  # fmt: skip
    db.commit()
    if not created:
        response.status_code = status.HTTP_200_OK
        return AiJobOut.model_validate(job)
    _enqueue(db, queue, job.id)
    db.refresh(job)
    return AiJobOut.model_validate(job)


@router.get("/ai/jobs", response_model=AiJobList, summary="내 AI 작업 목록")
def list_jobs(user: CurrentUser, user_db: UserDb, project_id: Annotated[uuid.UUID | None, Query()] = None) -> AiJobList:
    return AiJobList(items=[AiJobOut.model_validate(j) for j in service.list_jobs(user_db, user.id, project_id)])


@router.get("/ai/jobs/{job_id}", response_model=AiJobOut, summary="AI 작업 상태")
def get_job(job_id: uuid.UUID, user: CurrentUser, user_db: UserDb) -> AiJobOut:
    return AiJobOut.model_validate(service.get_job(user_db, user.id, job_id))


@router.get("/ai/jobs/{job_id}/result", response_model=AiJobResultOut, summary="AI 작업 결과(검토용 제안)")
def get_result(job_id: uuid.UUID, user: CurrentUser, user_db: UserDb) -> AiJobResultOut:
    return AiJobResultOut.model_validate(service.get_result(user_db, user.id, job_id))


@router.post(
    "/ai/jobs/{job_id}/result/decisions",
    response_model=AiJobResultOut,
    summary="AI 제안 적용·폐기 기록",
    description="스튜디오가 자막을 저장한 뒤, 적용·폐기한 제안 자막 id를 기록합니다. 자막 자체는 바꾸지 않습니다.",
    responses={409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def record_decisions(job_id: uuid.UUID, body: AiResultDecisions, user: CurrentUser, db: Db) -> AiJobResultOut:
    result = service.record_decisions(db, user.id, job_id, body.applied, body.discarded, body.reset)
    db.commit()
    db.refresh(result)
    return AiJobResultOut.model_validate(result)


@router.post(
    "/ai/jobs/{job_id}/cancel",
    response_model=AiJobOut,
    summary="AI 작업 취소",
    responses={409: {"model": ErrorResponse}},
)
def cancel_job(job_id: uuid.UUID, user: CurrentUser, db: Db, queue: QueueDep) -> AiJobOut:
    job = service.cancel_job(db, user.id, job_id)
    db.commit()
    if job.worker_task_id:
        try:
            queue.revoke(job.worker_task_id)
        except Exception as exc:  # the worker also checks the status, so this is best effort
            logger.warning("Could not revoke task for job id=%s: %s", job.id, type(exc).__name__)
    return AiJobOut.model_validate(job)


@router.post(
    "/ai/jobs/{job_id}/retry",
    response_model=AiJobOut,
    summary="실패·취소한 AI 작업 다시 시도",
    responses={409: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
def retry_job(job_id: uuid.UUID, user: CurrentUser, db: Db, provider: ProviderDep, queue: QueueDep) -> AiJobOut:
    job = service.retry_job(db, provider, user.id, job_id)
    db.commit()
    _enqueue(db, queue, job.id)
    db.refresh(job)
    return AiJobOut.model_validate(job)


@router.get("/ai/usage", response_model=AiUsageOut, summary="이번 달 AI 사용량")
def get_usage(user: CurrentUser, user_db: UserDb, settings: SettingsDep) -> AiUsageOut:
    u = usage.monthly_usage(user_db, user.id, settings.ai_monthly_limit_seconds)
    return AiUsageOut(
        period_month=u.period_month,
        reserved_seconds=u.reserved_seconds,
        settled_seconds=u.settled_seconds,
        limit_seconds=u.limit_seconds,
    )
