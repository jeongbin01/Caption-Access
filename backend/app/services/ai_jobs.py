"""AI caption jobs: request, status, cancel, retry, and the worker-side state transitions.

Status flow (matches the frontend `CaptionJobStatus`):

    queued -> processing -> needs-review -> completed (user applied the proposal)
       |          |
       |          +-> failed (error_code set; usage released)  -- retry --> queued
       +----------+-> canceled (by the user; usage released)    -- retry --> queued

`awaiting-consent` / `uploading` are not used by this API: the file is uploaded (with its
consent) before a job is requested. Duplicate protection:
- one active job per project (partial unique index uq_ai_jobs_one_active_per_project),
- an optional idempotency key per user (the same request twice returns the same job),
- the worker only claims a job that is still `queued` (row lock), so a redelivered task is a no-op.

Results are proposals stored in ai_job_results; they never touch caption_cues by themselves.
Writes run on the service session with explicit owner filters (users can only SELECT these
tables under RLS).
"""

import logging
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.ai import caption_quality, fusion
from app.ai.diarization import DiarizationProvider, NoDiarization
from app.ai.music import BACKGROUND_LABELS, MARKERS, MusicDetector, MusicSegment
from app.ai.providers import JobCanceledError, Transcript, TranscriptionProvider, ready_features
from app.ai.sound_events import AudioEventProvider, SoundEvent
from app.core.config import Settings
from app.core.errors import AppError, NotFoundError
from app.models import AiJob, AiJobResult, MediaAsset, Project
from app.models.ai import ACTIVE_JOB_STATUSES
from app.repositories import account as account_repo
from app.services import usage

logger = logging.getLogger("app.ai")

CONSENT_FOR = {"audio": "ai_audio_upload", "video": "ai_video_upload"}
RETRYABLE_STATUSES = ("failed", "canceled")
# Mean word probability below this marks a cue for review. A model score, not an accuracy figure.
LOW_CONFIDENCE = 0.6


class AiUnavailableError(AppError):
    def __init__(self) -> None:
        super().__init__(
            503,
            "ai_unavailable",
            "AI 자막 서비스가 아직 준비 중이에요. 지금은 직접 입력하거나 자막 파일을 가져와 주세요.",
        )


class FeatureNotReadyError(AppError):
    def __init__(self, features: list[str]) -> None:
        super().__init__(
            422,
            "feature_not_ready",
            "아직 준비 중인 AI 기능이 포함되어 있어요.",
            details=[{"field": "features", "not_ready": features}],
        )


class JobActiveError(AppError):
    def __init__(self) -> None:
        super().__init__(409, "job_already_active", "이 프로젝트에서 이미 진행 중인 AI 작업이 있어요.")


def _now() -> datetime:
    return datetime.now(UTC)


# --- requests (API) ---
def create_job(
    db: Session,
    settings: Settings,
    provider: TranscriptionProvider,
    owner_id: uuid.UUID,
    project_id: uuid.UUID,
    media_id: uuid.UUID,
    features: list[str],
    source_language: str,
    target_languages: list[str],
    idempotency_key: str | None,
    diarizer: DiarizationProvider | None = None,
    sound: AudioEventProvider | None = None,
    music: MusicDetector | None = None,
) -> tuple[AiJob, bool]:
    """Returns (job, created). With a known idempotency key the earlier job comes back unchanged."""
    if idempotency_key:
        existing = db.execute(
            select(AiJob).where(AiJob.owner_id == owner_id, AiJob.idempotency_key == idempotency_key)
        ).scalar_one_or_none()
        if existing is not None:
            if existing.project_id != project_id:
                raise AppError(409, "idempotency_conflict", "같은 요청 키가 다른 프로젝트에 이미 쓰였어요.")
            return existing, False

    if not provider.available():
        raise AiUnavailableError()
    ready = ready_features(provider, diarizer or NoDiarization(), sound, music)
    not_ready = [f for f in dict.fromkeys(features) if f not in ready]
    if not_ready:
        raise FeatureNotReadyError(not_ready)
    if "diarization" in features and "transcription" not in features:
        raise AppError(
            422, "feature_requires_transcription", "화자 분리는 음성 인식과 함께 요청해 주세요.",
            details=[{"field": "features", "requires": "transcription"}],
        )  # fmt: skip

    project = db.execute(
        select(Project.id).where(Project.id == project_id, Project.owner_id == owner_id)
    ).scalar_one_or_none()
    if project is None:
        raise NotFoundError("프로젝트를 찾을 수 없어요.")
    media = db.execute(
        select(MediaAsset).where(
            MediaAsset.id == media_id,
            MediaAsset.owner_id == owner_id,
            MediaAsset.project_id == project_id,
            MediaAsset.deleted_at.is_(None),
        )
    ).scalar_one_or_none()
    if media is None or media.status != "verified":
        raise NotFoundError("파일을 찾을 수 없어요. 프로젝트에 올린 파일을 선택해 주세요.")
    if media.expires_at <= _now() + timedelta(minutes=10):
        raise AppError(409, "media_expiring", "보관 기간이 거의 끝난 파일이에요. 파일을 다시 올려 주세요.")

    consent = account_repo.latest_consents(db, owner_id).get(CONSENT_FOR[media.kind])
    if consent is None or not consent.granted or consent.document_version != settings.upload_consent_version:
        raise AppError(403, "consent_required", "AI 처리를 요청하려면 먼저 업로드 동의가 필요해요.")

    if _active_job_id(db, project_id) is not None:
        raise JobActiveError()
    job = AiJob(
        owner_id=owner_id,
        project_id=project_id,
        media_asset_id=media.id,
        consent_record_id=consent.id,
        features=list(dict.fromkeys(features)),
        source_language=source_language,
        target_languages=target_languages,
        status="queued",
        idempotency_key=idempotency_key,
    )
    try:
        with db.begin_nested():
            db.add(job)
            db.flush()
    except IntegrityError as exc:  # a concurrent request won the race
        constraint = getattr(getattr(exc.orig, "diag", None), "constraint_name", "") or ""
        if constraint == "uq_ai_jobs_owner_idempotency" and idempotency_key:
            return create_job(db, settings, provider, owner_id, project_id, media_id, features, source_language,
                              target_languages, idempotency_key, diarizer, sound, music)  # fmt: skip
        raise JobActiveError() from exc
    db.refresh(job)
    logger.info("AI job created id=%s project=%s features=%s", job.id, project_id, job.features)
    return job, True


def _active_job_id(db: Session, project_id: uuid.UUID) -> uuid.UUID | None:
    return db.execute(
        select(AiJob.id).where(AiJob.project_id == project_id, AiJob.status.in_(ACTIVE_JOB_STATUSES))
    ).scalar_one_or_none()


def set_task_id(db: Session, job_id: uuid.UUID, task_id: str) -> None:
    db.execute(update(AiJob).where(AiJob.id == job_id).values(worker_task_id=task_id))


def mark_enqueue_failed(db: Session, job_id: uuid.UUID) -> None:
    _fail(db, job_id, "queue_unavailable", "작업 대기열에 연결하지 못했어요. 잠시 후 다시 시도해 주세요.")


def list_jobs(
    user_db: Session, owner_id: uuid.UUID, project_id: uuid.UUID | None = None, limit: int = 50
) -> list[AiJob]:
    query = select(AiJob).where(AiJob.owner_id == owner_id)
    if project_id is not None:
        query = query.where(AiJob.project_id == project_id)
    return list(user_db.execute(query.order_by(AiJob.created_at.desc()).limit(limit)).scalars())


def get_job(user_db: Session, owner_id: uuid.UUID, job_id: uuid.UUID) -> AiJob:
    job = user_db.execute(select(AiJob).where(AiJob.id == job_id, AiJob.owner_id == owner_id)).scalar_one_or_none()
    if job is None:
        raise NotFoundError("AI 작업을 찾을 수 없어요.")
    return job


def get_result(user_db: Session, owner_id: uuid.UUID, job_id: uuid.UUID) -> AiJobResult:
    get_job(user_db, owner_id, job_id)
    result = user_db.execute(
        select(AiJobResult)
        .where(AiJobResult.job_id == job_id, AiJobResult.owner_id == owner_id)
        .order_by(AiJobResult.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    if result is None:
        raise NotFoundError("아직 이 작업의 결과가 없어요.")
    return result


def _lock_owned(db: Session, owner_id: uuid.UUID, job_id: uuid.UUID) -> AiJob:
    job = db.execute(
        select(AiJob).where(AiJob.id == job_id, AiJob.owner_id == owner_id).with_for_update()
    ).scalar_one_or_none()
    if job is None:
        raise NotFoundError("AI 작업을 찾을 수 없어요.")
    return job


def record_decisions(
    db: Session,
    owner_id: uuid.UUID,
    job_id: uuid.UUID,
    applied: list[str],
    discarded: list[str],
    reset: list[str],
) -> AiJobResult:
    """Records which proposed captions the user applied to the project or discarded.

    The captions themselves are written by the studio through the normal cue save (revision
    checked, undoable); this only keeps the review state so it survives a reload. `reset` clears a
    decision (e.g. a discarded caption brought back). When every caption has a decision the job
    becomes `completed`; clearing one moves it back to `needs-review`. Row locks keep two tabs
    from losing each other's decisions.
    """
    job = _lock_owned(db, owner_id, job_id)
    if job.status not in ("needs-review", "completed"):
        raise AppError(409, "result_not_ready", "검토할 결과가 아직 없어요.")
    result = db.execute(
        select(AiJobResult)
        .where(AiJobResult.job_id == job_id, AiJobResult.owner_id == owner_id)
        .order_by(AiJobResult.created_at.desc())
        .limit(1)
        .with_for_update()
    ).scalar_one_or_none()
    payload = result.payload if result is not None and isinstance(result.payload, dict) else None
    if result is None or payload is None or not payload.get("captions"):
        raise AppError(409, "result_not_reviewable", "이 결과에는 검토할 통합 자막이 없어요.")
    known = {c["id"] for c in payload["captions"]}
    unknown = sorted({*applied, *discarded, *reset} - known)
    if unknown:
        raise AppError(
            422, "unknown_caption", "결과에 없는 자막이에요.", details=[{"field": "ids", "unknown": unknown[:20]}]
        )
    review = payload.get("review") or {}
    done_applied = (set(review.get("applied", [])) | set(applied)) - set(reset)
    done_discarded = ((set(review.get("discarded", [])) | set(discarded)) - done_applied) - set(reset)
    ordered = [c["id"] for c in payload["captions"]]
    result.payload = {
        **payload,
        "review": {
            "applied": [i for i in ordered if i in done_applied],
            "discarded": [i for i in ordered if i in done_discarded],
        },
    }
    now = _now()
    # ai_job_results allows one of applied_at / discarded_at (ck "decision").
    result.applied_at = (result.applied_at or now) if done_applied else None
    result.discarded_at = (result.discarded_at or now) if not done_applied and done_discarded else None
    finished = len(done_applied) + len(done_discarded) == len(known)
    if finished and job.status == "needs-review":
        job.status = "completed"
    elif not finished and job.status == "completed":
        job.status = "needs-review"
    db.flush()
    logger.info("AI result decisions job=%s applied=%d discarded=%d", job_id, len(done_applied), len(done_discarded))
    return result


def cancel_job(db: Session, owner_id: uuid.UUID, job_id: uuid.UUID) -> AiJob:
    """Stops a queued or running job. The worker notices at its next progress report."""
    job = _lock_owned(db, owner_id, job_id)
    if job.status not in ACTIVE_JOB_STATUSES:
        raise AppError(409, "job_not_active", "이미 끝난 작업이에요.")
    job.status = "canceled"
    job.progress = None
    job.finished_at = _now()
    usage.release(db, job.id)
    db.flush()
    logger.info("AI job canceled id=%s", job.id)
    return job


def retry_job(db: Session, provider: TranscriptionProvider, owner_id: uuid.UUID, job_id: uuid.UUID) -> AiJob:
    job = _lock_owned(db, owner_id, job_id)
    if job.status not in RETRYABLE_STATUSES:
        raise AppError(409, "job_not_retryable", "실패했거나 취소된 작업만 다시 시도할 수 있어요.")
    if job.attempts >= job.max_attempts:
        raise AppError(409, "retry_limit", "다시 시도할 수 있는 횟수를 모두 썼어요. 새 작업으로 요청해 주세요.")
    if not provider.available():
        raise AiUnavailableError()
    media = db.get(MediaAsset, job.media_asset_id) if job.media_asset_id else None
    if media is None or media.deleted_at is not None:
        raise AppError(409, "media_gone", "원본 파일이 삭제되어 다시 시도할 수 없어요. 파일을 다시 올려 주세요.")
    if _active_job_id(db, job.project_id) is not None:
        raise JobActiveError()
    job.status = "queued"
    job.progress = None
    job.error_code = None
    job.error_message = None
    job.started_at = None
    job.finished_at = None
    job.heartbeat_at = _now()  # while queued: when it was (last) handed to the broker
    try:
        with db.begin_nested():
            db.flush()
    except IntegrityError as exc:
        raise JobActiveError() from exc
    logger.info("AI job requeued by user id=%s attempt=%d", job.id, job.attempts + 1)
    return job


# --- worker side ---
@dataclass(frozen=True)
class ClaimedJob:
    id: uuid.UUID
    owner_id: uuid.UUID
    features: list[str]
    source_language: str
    media_key: str
    media_kind: str
    attempts: int
    max_attempts: int


def claim(db: Session, job_id: uuid.UUID) -> ClaimedJob | None:
    """queued -> processing. None when the job is gone, canceled or already taken (redelivery).

    Waits for the row lock instead of skipping it: the API may still hold it for a moment
    (storing worker_task_id right after enqueueing), and skipping would drop the job for good.
    A second delivery of the same task then sees `processing` and returns None.
    """
    job = db.execute(select(AiJob).where(AiJob.id == job_id).with_for_update()).scalar_one_or_none()
    if job is None or job.status != "queued":
        return None
    media = db.get(MediaAsset, job.media_asset_id) if job.media_asset_id else None
    if media is None or media.deleted_at is not None:
        _fail(db, job.id, "media_gone", "원본 파일이 삭제되어 처리할 수 없어요.")
        return None
    now = _now()
    job.status = "processing"
    job.attempts += 1
    job.progress = 0.0
    job.started_at = now
    job.heartbeat_at = now
    return ClaimedJob(
        job.id, job.owner_id, list(job.features), job.source_language, media.storage_path, media.kind, job.attempts,
        job.max_attempts,
    )  # fmt: skip


def report_progress(db: Session, job_id: uuid.UUID, progress: float) -> None:
    """Stores real progress and the heartbeat. Raises JobCanceledError if the user canceled."""
    row = db.execute(
        update(AiJob)
        .where(AiJob.id == job_id, AiJob.status == "processing")
        .values(progress=max(0.0, min(1.0, progress)), heartbeat_at=_now())
        .returning(AiJob.id)
    ).first()
    db.commit()
    if row is None:
        raise JobCanceledError()


def raw_cues(
    transcript: Transcript,
    effects: list[SoundEvent] | None = None,
    sound_model: str | None = None,
    music: list[MusicSegment] | None = None,
    music_model: str | None = None,
    music_model_version: str | None = None,
) -> list[dict[str, Any]]:
    """Each stage's own output as cue dicts, kept unchanged in the proposal (`payload["cues"]`) so the
    fused captions can always be rebuilt from it. Text is raw (no brackets, ♪ or speaker labels)."""
    cues = [
        {"start": s.start, "end": s.end, "kind": "dialogue", "text": s.text, "confidence": s.confidence,
         "speaker": s.speaker, "speaker_uncertain": s.speaker_uncertain, "overlap": s.overlap,
         "needs_review": (s.confidence is not None and s.confidence < LOW_CONFIDENCE) or s.speaker_uncertain
         or s.overlap,
         "source": "speech",
         # [start, end, text, probability]: kept for speaker alignment and precise cue splitting.
         "words": [[w.start, w.end, w.text, w.probability] for w in s.words]}
        for s in transcript.segments
    ]  # fmt: skip
    lang = _caption_lang(transcript.language)
    cues += [
        {"start": e.start, "end": e.end, "kind": "effect", "text": e.ko if lang == "ko" else e.en,
         "labels": {"ko": e.ko, "en": e.en}, "sound_key": e.key, "source_class": e.source_class,
         # Model score, not a probability of being right (docs/AI_SYSTEM.md).
         "confidence": e.score, "needs_review": e.needs_review, "speaker": None, "source": "sound-event",
         "model": sound_model}
        for e in effects or []
    ]  # fmt: skip
    cues += [
        {"start": m.start, "end": m.end, "kind": "music", "text": m.ko if lang == "ko" else m.en,
         "labels": {"ko": m.ko, "en": m.en}, "markers": MARKERS, "music_key": m.key, "source_class": m.source_class,
         "instrument_class": m.instrument_class, "instrument_score": m.instrument_score,
         # Music under speech: the editor decides whether to call it background music.
         "background_candidate": m.background_candidate,
         "background_labels": BACKGROUND_LABELS if m.background_candidate else None,
         # Mean model score over the segment, not a probability of being right (docs/AI_SYSTEM.md).
         "confidence": m.score, "peak_score": m.peak_score, "needs_review": m.needs_review, "speaker": None,
         "source": "music-detection", "model": music_model, "model_version": music_model_version}
        for m in music or []
    ]  # fmt: skip
    cues.sort(key=lambda c: (c["start"], c["kind"] != "dialogue"))
    return cues


def _caption_lang(language: str | None) -> str:
    return "ko" if (language or "").startswith("ko") or language in ("und", "", None) else "en"


def build_captions(
    raw: list[dict[str, Any]],
    duration: float | None,
    language: str | None,
    stages: dict[str, dict[str, Any]],
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Fused CC captions + quality check + summary. Never raises: a fusion error is recorded as a failed
    "captions" stage and the raw stage cues are kept as they are."""
    started = time.monotonic()
    lang = _caption_lang(language)
    try:
        captions = fusion.fuse(
            raw, duration, lang, (stages.get("transcription") or {}).get("model"),
            (stages.get("diarization") or {}).get("model"),
        )  # fmt: skip
        quality = caption_quality.check(
            captions, duration, quality_limits(settings, lang),
            diarization_ok=(stages.get("diarization") or {}).get("status") == "ok",
        )  # fmt: skip
    except Exception as exc:
        logger.exception("Caption fusion failed (%s); keeping the stage results", type(exc).__name__)
        return {"captions": [], "quality": None, "summary": None,
                "stage": {"status": "failed", "error_code": "caption_fusion_failed",
                          "message": "자막을 하나로 합치지 못했어요. 단계별 분석 결과는 그대로 남겨 두었어요."}}  # fmt: skip
    by_kind = {k: sum(c["kind"] == k for c in captions) for k in fusion.KINDS}
    summary = {
        "language": lang, "media_seconds": round(duration, 3) if duration else None,
        "total": len(captions), "dialogue": by_kind["dialogue"], "effect": by_kind["effect"], "music": by_kind["music"],
        "speakers": len({c["speaker"] for c in captions if c.get("speaker")}),
        "music_segments": len({c["segment_id"] for c in captions if c["kind"] == "music"}),
        "needs_review": quality["cues_for_review"], "errors": quality["counts"]["error"],
        "warnings": quality["counts"]["warning"],
    }  # fmt: skip
    stage = {"status": "ok", "cues": len(captions), "seconds": round(time.monotonic() - started, 3)}
    return {"captions": captions, "quality": quality, "summary": summary, "stage": stage}


def quality_limits(settings: Settings | None, lang: str) -> caption_quality.QualityLimits:
    base = caption_quality.DEFAULT_LIMITS["ko" if lang == "ko" else "en"]
    if settings is None:
        return base
    return caption_quality.QualityLimits(
        min_duration=settings.caption_min_duration, max_duration=settings.caption_max_duration,
        max_cps=settings.caption_max_cps_ko if lang == "ko" else settings.caption_max_cps_en,
        max_chars=settings.caption_max_chars_ko if lang == "ko" else settings.caption_max_chars_en,
    )  # fmt: skip


def outcome(stages: dict[str, dict[str, Any]], total: int) -> str:
    """complete | partial | empty (every stage ran, nothing was detected)."""
    if any(st.get("status") != "ok" for st in stages.values()):
        return "partial"
    return "complete" if total else "empty"


def complete_with_proposal(
    db: Session,
    job_id: uuid.UUID,
    transcript: Transcript,
    provider: TranscriptionProvider,
    billed_seconds: int,
    stages: dict[str, dict[str, Any]] | None = None,
    effects: list[SoundEvent] | None = None,
    sound_model: str | None = None,
    music: list[MusicSegment] | None = None,
    music_model: str | None = None,
    music_model_version: str | None = None,
    raw: list[dict[str, Any]] | None = None,
    fused: dict[str, Any] | None = None,
    duration: float | None = None,
) -> bool:
    """processing -> needs-review with the proposal stored. False if canceled meanwhile.

    `stages` records each requested stage ({"status": "ok"|"failed", ...}), keyed by feature name.
    A failed optional stage (diarization, sound-description, music-description) keeps the other cues
    and is not charged: partial success. The payload keeps each stage's raw cues (`cues`, shown as
    `items`) next to the fused CC captions (`captions`), their quality check and a summary.
    """
    job = db.execute(select(AiJob).where(AiJob.id == job_id).with_for_update()).scalar_one_or_none()
    if job is None or job.status != "processing":
        return False
    stages = dict(stages or {"transcription": {"status": "ok", "provider": provider.name, "model": provider.model}})
    if raw is None:
        raw = raw_cues(transcript, effects, sound_model, music, music_model, music_model_version)
    if fused is None:
        fused = build_captions(raw, duration or transcript.duration_seconds, transcript.language, stages)
    stages["captions"] = fused["stage"]
    summary = fused["summary"]
    if summary is not None:
        summary["result"] = outcome(stages, summary["total"])
        summary["failed_stages"] = sorted(n for n, st in stages.items() if st.get("status") != "ok")
    db.add(
        AiJobResult(
            job_id=job.id, owner_id=job.owner_id, kind="cues", language=transcript.language,
            payload={"cues": raw, "stages": stages, "captions": fused["captions"], "quality": fused["quality"],
                     "summary": summary},
            item_count=len(raw), provider=provider.name, model=provider.model,
        )
    )  # fmt: skip
    job.status = "needs-review"
    job.progress = 1.0
    job.billed_seconds = billed_seconds
    job.finished_at = _now()
    failed = [name for name, stage in stages.items() if stage.get("status") != "ok"]
    if failed:
        usage.release(db, job.id, failed)
    usage.settle(db, job.id)
    return True


def _fail(db: Session, job_id: uuid.UUID, code: str, message: str) -> None:
    db.execute(
        update(AiJob)
        .where(AiJob.id == job_id, AiJob.status.in_(ACTIVE_JOB_STATUSES))
        .values(status="failed", error_code=code[:64], error_message=message, progress=None, finished_at=_now())
    )
    usage.release(db, job_id)


def fail(db: Session, job_id: uuid.UUID, code: str, message: str) -> None:
    _fail(db, job_id, code, message)
    logger.warning("AI job failed id=%s code=%s", job_id, code)


def requeue_for_retry(db: Session, job_id: uuid.UUID) -> bool:
    """Automatic retry after a transient error. False when attempts are used up (then failed)."""
    job = db.execute(select(AiJob).where(AiJob.id == job_id).with_for_update()).scalar_one_or_none()
    if job is None or job.status != "processing":
        return False
    usage.release(db, job.id)
    if job.attempts >= job.max_attempts:
        _fail(db, job.id, "ai_retry_exhausted", "여러 번 시도했지만 처리하지 못했어요. 잠시 후 다시 요청해 주세요.")
        return False
    job.status = "queued"
    job.progress = None
    job.heartbeat_at = _now()
    return True


def recover_stale(db: Session, stale_after: timedelta, now: datetime | None = None) -> tuple[list[uuid.UUID], int]:
    """Jobs whose worker died (no heartbeat): requeue if attempts remain, else fail.

    Returns (job ids to enqueue again, number failed).
    """
    now = now or _now()
    rows = (
        db.execute(
            select(AiJob)
            .where(AiJob.status == "processing", AiJob.heartbeat_at < now - stale_after)
            .with_for_update(skip_locked=True)
            .limit(100)
        )
        .scalars()
        .all()
    )
    requeue: list[uuid.UUID] = []
    failed = 0
    for job in rows:
        usage.release(db, job.id)
        if job.attempts >= job.max_attempts:
            _fail(db, job.id, "worker_lost", "처리 서버가 중단되어 작업을 끝내지 못했어요. 다시 시도해 주세요.")
            failed += 1
        else:
            job.status = "queued"
            job.progress = None
            job.heartbeat_at = now
            requeue.append(job.id)
    if rows:
        logger.warning("Recovered %d stale AI job(s): %d requeued, %d failed", len(rows), len(requeue), failed)
    return requeue, failed


def find_long_queued(db: Session, queued_after: timedelta, now: datetime | None = None) -> list[uuid.UUID]:
    """Queued jobs nobody has picked up for `queued_after`: their broker message may be lost
    (e.g. Redis restarted without its data). The caller resends only those whose message is gone.

    While a job is queued, `heartbeat_at` holds when it was last handed to the broker (or checked
    here); a new job has none, so its creation time counts. Each candidate is stamped now, so it is
    checked again only after another `queued_after`. Rows another recovery run holds are skipped.
    """
    now = now or _now()
    rows = (
        db.execute(
            select(AiJob)
            .where(AiJob.status == "queued", func.coalesce(AiJob.heartbeat_at, AiJob.created_at) < now - queued_after)
            .order_by(AiJob.created_at)
            .with_for_update(skip_locked=True)
            .limit(100)
        )
        .scalars()
        .all()
    )
    for job in rows:
        job.heartbeat_at = now
    return [job.id for job in rows]
