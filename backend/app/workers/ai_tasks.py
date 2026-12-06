"""AI worker tasks.

ai.process_job runs one job through: claim -> fetch media -> FFmpeg audio extraction ->
usage reservation -> [transcription] -> [speaker diarization] -> [audio tagging -> sound events, music]
-> CC caption fusion + quality check (app.ai.fusion, app.ai.caption_quality) -> proposal saved
(needs-review) + usage settled. Permission and AI-consent checks run when the job is requested
(app.services.ai_jobs.create_job). If every requested stage fails the job fails. Every failure path releases the reservation;
cancellation is noticed at each progress report. Diarization, sound events and music are optional:
if one fails, the other cues are kept (partial success) and only that stage's usage is released.
Sound events and music share one tagging run of the same model (never run twice per job).

ai.recover_stale (beat, every 5 min) requeues jobs whose worker died mid-way, and resends jobs
queued for long whose broker message is gone (e.g. Redis restarted empty). A job whose message is
still waiting in the broker is left alone; a duplicate message is harmless (claim runs a job once).

The work itself lives in `run_job` (plain function, testable without Celery).
"""

import ctypes
import logging
import re
import shutil
import tempfile
import time
import uuid
from datetime import timedelta
from pathlib import Path

from celery.signals import worker_ready
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from app.ai import audio
from app.ai.diarization import DiarizationFailedError, DiarizationProvider
from app.ai.music import MusicDetectionFailedError, MusicDetector, MusicSegment
from app.ai.providers import (
    JobCanceledError,
    ProviderError,
    Transcript,
    TranscriptionProvider,
    get_diarizer,
    get_music_detector,
    get_provider,
    get_sound_detector,
)
from app.ai.sound_events import AudioEventProvider, SoundDetectionFailedError, SoundEvent, Tagging
from app.ai.speakers import assign_speakers
from app.ai.stages import CAPTIONS_DONE, EXTRACT_DONE, TAGGING_STAGES, stage_plan
from app.core.config import Settings, get_settings
from app.db.session import get_session_factory
from app.models import AiJob
from app.services import ai_jobs, usage
from app.storage import Storage, StorageError, get_storage
from app.workers.celery_app import celery_app, redis_client
from app.workers.locks import single_run

logger = logging.getLogger("app.ai")

RETRY_BACKOFF_SECONDS = (30, 120, 600)


class JobTimeoutError(ProviderError):
    code = "ai_timeout"
    message = "처리 시간이 너무 오래 걸려 중단했어요. 더 짧은 파일로 나누어 다시 시도해 주세요."


def run_job(
    job_id: uuid.UUID,
    factory: sessionmaker[Session],
    storage: Storage,
    provider: TranscriptionProvider,
    settings: Settings,
    diarizer: DiarizationProvider | None = None,
    sound: AudioEventProvider | None = None,
    music: MusicDetector | None = None,
) -> str:
    """Returns the outcome: skipped | needs-review | canceled | failed | retry."""
    with factory() as db:
        claimed = ai_jobs.claim(db, job_id)
        db.commit()
    if claimed is None:
        logger.info("AI job id=%s not claimable (canceled, done or already running)", job_id)
        return "skipped"

    deadline = time.monotonic() + settings.ai_job_timeout_seconds
    # Wall-clock seconds per step, logged once per job (performance tracking; not part of the result).
    timings: dict[str, float] = {}
    job_started = mark = time.monotonic()

    def lap(name: str) -> None:
        nonlocal mark
        now = time.monotonic()
        timings[name] = round(now - mark, 3)
        mark = now

    def progress(value: float) -> None:
        if time.monotonic() > deadline:
            raise JobTimeoutError()
        with factory() as db:
            ai_jobs.report_progress(db, job_id, value)

    def finish_failed(code: str, message: str) -> str:
        with factory() as db:
            ai_jobs.fail(db, job_id, code, message)
            db.commit()
        return "failed"

    work = Path(tempfile.mkdtemp(prefix=f"{WORK_PREFIX}{job_id}-"))
    try:
        if not provider.available():
            return finish_failed("ai_unavailable", "AI 자막 서비스가 아직 준비 중이에요.")
        src = work / f"source.{claimed.media_key.rsplit('.', 1)[-1]}"
        try:
            storage.download_to(claimed.media_key, src)
        except StorageError as exc:
            logger.error("AI job id=%s could not read media: %s", job_id, exc)
            return finish_failed("media_unreadable", "원본 파일을 읽지 못했어요. 파일을 다시 올려 주세요.")
        lap("download")
        progress(0.02)

        wav = work / "audio.wav"
        info = audio.extract_audio(
            src, wav, timeout=settings.ffmpeg_timeout_seconds, max_seconds=settings.ai_max_media_seconds
        )
        src.unlink(missing_ok=True)
        lap("extract")
        progress(EXTRACT_DONE)

        seconds = usage.billable_seconds(info.duration_seconds)
        with factory() as db:
            usage.reserve(db, claimed.owner_id, job_id, claimed.features, seconds, settings.ai_monthly_limit_seconds)
            db.commit()

        lap("reserve")
        plan = stage_plan(claimed.features)

        def stage_progress(*names: str):  # noqa: ANN202
            start, end = min(plan[n][0] for n in names), max(plan[n][1] for n in names)
            return lambda value: progress(start + (end - start) * max(0.0, min(1.0, value)))

        stages: dict[str, dict] = {}
        t0 = time.monotonic()
        if "transcription" in plan:
            transcript = provider.transcribe(wav, claimed.source_language, stage_progress("transcription"))
            stages["transcription"] = {"status": "ok", "provider": provider.name, "model": provider.model,
                                       "language": transcript.language, "cues": len(transcript.segments),
                                       "seconds": round(time.monotonic() - t0, 2)}  # fmt: skip
        else:  # effects only: no speech captions requested
            lang = claimed.source_language.split("-")[0] if claimed.source_language != "auto" else "und"
            transcript = Transcript(lang, [], None, info.duration_seconds)
        lap("transcription")
        release_memory()
        if "diarization" in plan:
            t0 = time.monotonic()
            transcript, stages["diarization"] = _diarize(
                job_id, wav, transcript, diarizer, stage_progress("diarization")
            )
            stages["diarization"]["seconds"] = round(time.monotonic() - t0, 2)
        lap("diarization")
        release_memory()
        effects: list[SoundEvent] = []
        music_segments: list[MusicSegment] = []
        tagging = [n for n in TAGGING_STAGES if n in plan]
        if tagging:
            effects, music_segments, tag_stages = _tag_audio(
                job_id, wav, sound, music, tagging, stage_progress(*tagging)
            )
            stages.update(tag_stages)
        lap("tagging")
        if stages and all(st.get("status") != "ok" for st in stages.values()):
            # Nothing that was asked for could run: a clear failure, not an empty proposal.
            first = next(iter(stages.values()))
            return finish_failed(
                first.get("error_code", "ai_failed"), "요청한 AI 분석을 모두 하지 못했어요. 다시 시도해 주세요."
            )
        raw = ai_jobs.raw_cues(
            transcript, effects, sound.model if sound else None, music_segments, music.model if music else None,
            music.model_version if music else None,
        )  # fmt: skip
        fused = ai_jobs.build_captions(raw, info.duration_seconds, transcript.language, stages, settings)
        lap("captions")
        progress(CAPTIONS_DONE)
        with factory() as db:
            saved = ai_jobs.complete_with_proposal(
                db, job_id, transcript, provider, seconds, stages, raw=raw, fused=fused,
                duration=info.duration_seconds,
            )  # fmt: skip
            if not saved:
                usage.release(db, job_id)
            db.commit()
        lap("save")
        timings["total"] = round(time.monotonic() - job_started, 3)
        logger.info("AI job id=%s timings %s", job_id, " ".join(f"{k}={v}" for k, v in timings.items()))
        logger.info("AI job id=%s %s (%d s audio, %d cues, lang=%s, %s)", job_id, "done" if saved else "canceled",
                    seconds, len(transcript.segments), transcript.language, provider.model)  # fmt: skip
        return "needs-review" if saved else "canceled"
    except JobCanceledError:
        with factory() as db:
            usage.release(db, job_id)
            db.commit()
        logger.info("AI job id=%s canceled while running", job_id)
        return "canceled"
    except usage.QuotaExceededError as exc:
        return finish_failed("quota_exceeded", exc.message)
    except audio.AudioError as exc:
        return finish_failed(exc.code, exc.message)
    except ProviderError as exc:
        if exc.retryable:
            with factory() as db:
                again = ai_jobs.requeue_for_retry(db, job_id)
                db.commit()
            return "retry" if again else "failed"
        return finish_failed(exc.code, exc.message)
    except Exception:
        logger.exception("AI job id=%s crashed", job_id)
        return finish_failed("internal_error", "처리 중 오류가 발생했어요. 다시 시도해 주세요.")
    finally:
        shutil.rmtree(work, ignore_errors=True)
        release_memory()


WORK_PREFIX = "ai-"


def clean_leftover_work(tmp: Path | None = None) -> int:
    """Removes job folders a killed worker left behind (SIGKILL/OOM skip the `finally` cleanup).
    Runs when the worker starts, before it takes any task, so no live job owns them."""
    removed = 0
    for path in Path(tmp or tempfile.gettempdir()).glob(f"{WORK_PREFIX}*"):
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
            removed += 1
    if removed:
        logger.warning("Removed %d leftover AI work folder(s) from an earlier crash", removed)
    return removed


@worker_ready.connect
def _on_worker_ready(**_: object) -> None:
    clean_leftover_work()


def _load_malloc_trim():  # noqa: ANN202
    try:
        return ctypes.CDLL("libc.so.6").malloc_trim
    except (OSError, AttributeError):  # not glibc (macOS, musl, Windows): nothing to trim
        return None


_malloc_trim = _load_malloc_trim()


def release_memory() -> None:
    """Hands freed heap back to the OS between stages and after a job.

    The worker keeps the models loaded, but each stage's buffers (Whisper decoding, diarization
    embeddings) are freed into glibc's heap and stay counted against the worker's memory limit
    until trimmed. Measured on a 10-minute file: memory kept after the job 1,518 -> 813 MiB,
    peak 1,554 -> 1,444 MiB (docs/STEP_07_REPORT.md)."""
    if _malloc_trim is not None:
        _malloc_trim(0)


def _diarize(
    job_id: uuid.UUID,
    wav: Path,
    transcript: Transcript,
    diarizer: DiarizationProvider | None,
    on_progress,  # noqa: ANN001
) -> tuple[Transcript, dict]:
    """Adds speakers to the cues. Any diarization failure keeps the speech cues unchanged.
    Cancellation and the job time limit still stop the whole job."""
    if diarizer is None or not diarizer.available():
        return transcript, {"status": "failed", "error_code": "diarization_unavailable",
                            "message": "화자 분리 모델이 준비되지 않아 음성 자막만 만들었어요."}  # fmt: skip
    if not transcript.segments:
        return transcript, {"status": "ok", "provider": diarizer.name, "model": diarizer.model, "speakers": 0,
                            "turns": 0, "note": "no speech"}  # fmt: skip
    started = time.monotonic()
    try:
        turns = diarizer.diarize(wav, on_progress)
    except (JobCanceledError, JobTimeoutError):
        raise
    except Exception as exc:
        code = exc.code if isinstance(exc, ProviderError) else "diarization_failed"
        logger.warning("AI job id=%s diarization failed (%s); keeping speech cues", job_id, type(exc).__name__)
        return transcript, {"status": "failed", "error_code": code, "message": DiarizationFailedError.message}
    cues = assign_speakers(transcript.segments, turns)
    speakers = sorted({c.speaker for c in cues if c.speaker})
    logger.info("AI job id=%s diarization: %d turns, %d speakers in %.1fs", job_id, len(turns), len(speakers),
                time.monotonic() - started)  # fmt: skip
    stage = {
        "status": "ok", "provider": diarizer.name, "model": diarizer.model, "speakers": len(speakers),
        "turns": len(turns), "uncertain_cues": sum(c.speaker_uncertain for c in cues),
        "overlap_cues": sum(c.overlap for c in cues),
    }  # fmt: skip
    return Transcript(transcript.language, cues, transcript.language_probability, transcript.duration_seconds), stage


_UNAVAILABLE = {
    "sound-description": ("sound_unavailable", "효과음 모델이 준비되지 않아 효과음 자막은 만들지 않았어요."),
    "music-description": ("music_unavailable", "음악 감지 모델이 준비되지 않아 음악 자막은 만들지 않았어요."),
}
_FAILED = {"sound-description": SoundDetectionFailedError, "music-description": MusicDetectionFailedError}


def _tag_audio(
    job_id: uuid.UUID,
    wav: Path,
    sound: AudioEventProvider | None,
    music: MusicDetector | None,
    wanted: list[str],
    on_progress,  # noqa: ANN001
) -> tuple[list[SoundEvent], list[MusicSegment], dict[str, dict]]:
    """Runs the tagging model once, then derives sound events and/or music from the same scores.

    A tagging failure fails every requested tagging stage; a failure while reading music (or
    effects) out of the scores fails only that stage. Other stages' cues are always kept.
    Cancellation and the job time limit still stop the whole job."""
    tagger = sound if sound is not None else (music.tagger if music is not None else None)
    stages: dict[str, dict] = {}

    def failed(name: str, code: str | None = None) -> dict:
        err = _FAILED[name]
        return {"status": "failed", "error_code": code or err.code, "message": err.message}

    if tagger is None or not tagger.available():
        for name in wanted:
            code, message = _UNAVAILABLE[name]
            stages[name] = {"status": "failed", "error_code": code, "message": message}
        return [], [], stages
    started = time.monotonic()
    try:
        result: Tagging = tagger.analyze(wav, on_progress)
    except (JobCanceledError, JobTimeoutError):
        raise
    except Exception as exc:
        code = exc.code if isinstance(exc, ProviderError) else None
        logger.warning("AI job id=%s audio tagging failed (%s); keeping other cues", job_id, type(exc).__name__)
        return [], [], {name: failed(name, code if name == "sound-description" else None) for name in wanted}
    tag_seconds = time.monotonic() - started
    shared = {"tagging_seconds": round(tag_seconds, 2), "shared_tagging": len(wanted) > 1,
              "window_seconds": result.window, "hop_seconds": result.hop}  # fmt: skip

    effects: list[SoundEvent] = []
    if "sound-description" in wanted:
        t0 = time.monotonic()
        try:
            effects = tagger.events(result)
            stages["sound-description"] = {
                "status": "ok", "provider": tagger.name, "model": tagger.model, "events": len(effects),
                "review_events": sum(e.needs_review for e in effects), "labels": sorted({e.key for e in effects}),
                **shared, "seconds": round(tag_seconds + time.monotonic() - t0, 2),
            }  # fmt: skip
        except Exception as exc:
            logger.warning("AI job id=%s sound events failed (%s); keeping other cues", job_id, type(exc).__name__)
            stages["sound-description"] = failed("sound-description")
        logger.info("AI job id=%s sound detection: %d events", job_id, len(effects))

    segments: list[MusicSegment] = []
    if "music-description" in wanted:
        t0 = time.monotonic()
        try:
            if music is None:
                raise MusicDetectionFailedError()
            segments = music.segments(result)
            stages["music-description"] = {
                "status": "ok", "provider": music.name, "model": music.model, "model_version": music.model_version,
                "segments": len(segments), "review_segments": sum(m.needs_review for m in segments),
                "labels": sorted({m.key for m in segments}),
                "background_candidates": sum(m.background_candidate for m in segments),
                "music_seconds": round(sum(m.end - m.start for m in segments), 2),
                "threshold": music.threshold, "min_seconds": music.min_seconds, "merge_gap": music.merge_gap,
                # Boundaries are window-based: about ±1 hop plus the window's reach, not sample-exact.
                **shared,
                "seconds": round((0 if "sound-description" in wanted else tag_seconds) + time.monotonic() - t0, 2),
            }  # fmt: skip
        except Exception as exc:
            logger.warning("AI job id=%s music detection failed (%s); keeping other cues", job_id, type(exc).__name__)
            stages["music-description"] = failed("music-description")
        logger.info("AI job id=%s music detection: %d segments", job_id, len(segments))
    return effects, segments, stages


@celery_app.task(name="ai.process_job", acks_late=True)
def process_job(job_id: str) -> str:
    settings = get_settings()
    outcome = run_job(
        uuid.UUID(job_id), get_session_factory(), get_storage(), get_provider(settings), settings,
        get_diarizer(settings), get_sound_detector(settings), get_music_detector(settings),
    )  # fmt: skip
    if outcome == "retry":
        with get_session_factory()() as db:
            attempts = db.execute(select(AiJob.attempts).where(AiJob.id == uuid.UUID(job_id))).scalar_one_or_none() or 1
        delay = RETRY_BACKOFF_SECONDS[min(attempts, len(RETRY_BACKOFF_SECONDS)) - 1]
        process_job.apply_async(args=[job_id], countdown=delay)
        logger.info("AI job id=%s retry scheduled in %ds", job_id, delay)
    return outcome


# Messages the broker still holds for a job: waiting in the queue, or taken by a worker but not
# acknowledged yet (kombu's Redis transport keeps those in the "unacked" hash, ETA retries included).
_BROKER_SCAN_LIMIT = 5000


def job_ids_in_broker(client: Redis, queue: str) -> set[str] | None:
    """Job ids that still have an ai.process_job message in Redis. None when the queue is too long to
    scan (then nothing is resent: a long queue means the jobs are waiting, not lost)."""
    keys = [queue, *(f"{queue}{p}" for p in range(1, 10))]  # kombu's priority sub-queues
    pipe = client.pipeline(transaction=True)  # one atomic snapshot of the queue and the unacked hash
    for key in keys:
        pipe.llen(key)
    pipe.hlen("unacked")
    if sum(pipe.execute()) > _BROKER_SCAN_LIMIT:
        return None
    for key in keys:
        pipe.lrange(key, 0, -1)
    pipe.hvals("unacked")
    raw = [m for chunk in pipe.execute() for m in chunk]
    found: set[str] = set()
    for message in raw:
        text = message.decode("utf-8", "replace") if isinstance(message, bytes) else str(message)
        if "ai.process_job" not in text:
            continue
        # The job id is the task's only argument; its repr sits in the (unencoded) headers.
        start = text.find("argsrepr")
        if start != -1:
            found.update(_UUID.findall(text[start : start + 200]))
    return found


_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


@celery_app.task(name="ai.recover_stale")
def recover_stale_jobs() -> dict[str, int | bool]:
    settings = get_settings()
    client = redis_client()
    with single_run(client, "ai.recover_stale", 4 * 60) as acquired:
        if not acquired:
            return {"skipped": True, "requeued": 0, "failed": 0, "resent": 0}
        with get_session_factory()() as db:
            requeue, failed = ai_jobs.recover_stale(db, timedelta(seconds=settings.ai_stale_after_seconds))
            waiting = ai_jobs.find_long_queued(db, timedelta(seconds=settings.ai_queued_stale_after_seconds))
            db.commit()
        resend: list[uuid.UUID] = []
        if waiting:
            try:
                pending = job_ids_in_broker(client, celery_app.conf.task_default_queue)
            except RedisError as exc:  # can't tell lost from waiting: try again next run
                logger.warning("Could not read the broker queue: %s", exc)
                pending = None
            if pending is not None:
                resend = [job_id for job_id in waiting if str(job_id) not in pending]
    for job_id in requeue + resend:
        task_id = process_job.delay(str(job_id)).id
        if job_id in resend:
            with get_session_factory()() as db:
                ai_jobs.set_task_id(db, job_id, task_id)
                db.commit()
    if resend:
        logger.warning("Resent %d queued AI job(s) whose broker message was lost: %s", len(resend),
                       ", ".join(str(j) for j in resend))  # fmt: skip
    return {"skipped": False, "requeued": len(requeue), "failed": failed, "resent": len(resend)}
