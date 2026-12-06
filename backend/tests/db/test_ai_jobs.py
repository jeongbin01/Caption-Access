"""AI jobs against the real (test) database: API, worker pipeline, usage, recovery, purge protection.

`ScriptedProvider` is a test double that lives only here: the app itself has no provider that
returns output, so every path that needs a result is exercised with this stand-in.
"""

import shutil
import subprocess
import threading
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.ai.diarization import SpeakerTurn
from app.ai.music import MusicDetector, MusicSegment
from app.ai.providers import ProviderTransientError, Segment, Transcript, Word
from app.ai.sound_events import SoundEvent, Tagging
from app.api.v1.ai import diarizer_dep, music_dep, provider_dep, sound_dep
from app.api.v1.media import get_storage
from app.core.config import get_settings
from app.services import ai_jobs, usage
from app.services import media as media_service
from app.storage import LocalStorage
from app.workers.ai_tasks import run_job
from app.workers.queue import get_job_queue
from tests.db.conftest import auth

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg가 없으면 건너뜀")


class ScriptedProvider:
    name = "test-double"
    model = "scripted"

    def __init__(self, available: bool = True, fail: Exception | None = None) -> None:
        self._available = available
        self._fail = fail
        self.calls = 0

    def available(self) -> bool:
        return self._available

    def transcribe(self, audio: Path, language: str, on_progress) -> Transcript:  # noqa: ANN001
        self.calls += 1
        assert audio.suffix == ".wav" and audio.stat().st_size > 44
        on_progress(0.5)
        if self._fail:
            raise self._fail
        on_progress(1.0)
        return Transcript(language="ko", segments=[Segment(0.0, 1.0, "안녕하세요", 0.9), Segment(1.0, 2.0, "음", 0.3)])


class RecordingQueue:
    def __init__(self) -> None:
        self.enqueued: list[uuid.UUID] = []
        self.revoked: list[str] = []
        self.broken = False

    def enqueue(self, job_id: uuid.UUID) -> str:
        if self.broken:
            raise ConnectionError("broker down")
        self.enqueued.append(job_id)
        return f"task-{len(self.enqueued)}"

    def revoke(self, task_id: str) -> None:
        self.revoked.append(task_id)


@pytest.fixture
def storage(app: FastAPI, tmp_path: Path) -> LocalStorage:
    s = LocalStorage(str(tmp_path / "storage"))
    app.dependency_overrides[get_storage] = lambda: s
    return s


@pytest.fixture
def provider(app: FastAPI) -> ScriptedProvider:
    p = ScriptedProvider()
    app.dependency_overrides[provider_dep] = lambda: p
    return p


@pytest.fixture
def queue(app: FastAPI) -> RecordingQueue:
    q = RecordingQueue()
    app.dependency_overrides[get_job_queue] = lambda: q
    return q


@pytest.fixture(scope="module")
def wav_bytes(tmp_path_factory: pytest.TempPathFactory) -> bytes:
    out = tmp_path_factory.mktemp("media") / "tone.wav"
    subprocess.run(  # noqa: S603
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=2",  # noqa: S607
         str(out)],
        check=True,
    )  # fmt: skip
    return out.read_bytes()


@pytest.fixture
def owner(api: TestClient, make_user, storage: LocalStorage, wav_bytes: bytes) -> Iterator[dict]:  # noqa: ANN001
    uid, email = make_user("AI 사용자")
    headers = auth(uid, email)
    pid = api.post("/api/v1/projects", json={"title": "AI 프로젝트"}, headers=headers).json()["id"]
    version = get_settings().upload_consent_version
    res = api.post(
        "/api/v1/me/consents",
        json={"consent_type": "ai_audio_upload", "granted": True, "document_version": version},
        headers=headers,
    )
    assert res.status_code == 201, res.text
    up = api.post(
        f"/api/v1/projects/{pid}/media",
        params={"kind": "audio", "filename": "tone.wav"},
        content=wav_bytes,
        headers={**headers, "Content-Type": "audio/wav"},
    )
    assert up.status_code == 201, up.text
    yield {"uid": uid, "headers": headers, "project": pid, "media": up.json()["id"]}


@pytest.fixture
def factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def _create(api: TestClient, owner: dict, **extra: object):  # noqa: ANN202
    body = {"media_id": owner["media"], "features": ["transcription"], "source_language": "ko", **extra}
    return api.post(f"/api/v1/projects/{owner['project']}/ai/jobs", json=body, headers=owner["headers"])


def _usage(engine: Engine, job_id: str) -> list[tuple[str, int]]:
    with engine.connect() as c:
        return [tuple(r) for r in c.execute(
            text("select status, quantity_seconds from public.usage_records where job_id = :j"), {"j": job_id}
        )]  # fmt: skip


def test_status_reports_unavailable_without_a_provider(api: TestClient, owner: dict, queue: RecordingQueue) -> None:
    body = api.get("/api/v1/ai/status", headers=owner["headers"]).json()
    assert body["available"] is False and body["provider"] is None
    assert all(f["ready"] is False for f in body["features"])
    res = _create(api, owner)
    assert res.status_code == 503 and res.json()["error"]["code"] == "ai_unavailable"
    assert queue.enqueued == []


def test_create_validates_and_prevents_duplicates(
    api: TestClient, owner: dict, provider: ScriptedProvider, queue: RecordingQueue, make_user
) -> None:  # noqa: ANN001
    res = _create(api, owner, features=["transcription", "translation"])
    assert res.status_code == 422 and res.json()["error"]["code"] == "feature_not_ready"
    assert _create(api, owner, media_id=str(uuid.uuid4())).status_code == 404

    first = _create(api, owner, idempotency_key="req-0001")
    assert first.status_code == 201, first.text
    job = first.json()
    assert job["status"] == "queued" and job["progress"] is None
    assert queue.enqueued == [uuid.UUID(job["id"])]

    again = _create(api, owner, idempotency_key="req-0001")
    assert again.status_code == 200 and again.json()["id"] == job["id"]
    dup = _create(api, owner)
    assert dup.status_code == 409 and dup.json()["error"]["code"] == "job_already_active"
    assert len(queue.enqueued) == 1

    # Another user can't see or touch it.
    uid2, email2 = make_user("남")
    other = auth(uid2, email2)
    assert api.get(f"/api/v1/ai/jobs/{job['id']}", headers=other).status_code == 404
    assert api.post(f"/api/v1/ai/jobs/{job['id']}/cancel", headers=other).status_code == 404
    listed = api.get("/api/v1/ai/jobs", params={"project_id": owner["project"]}, headers=owner["headers"]).json()
    assert [j["id"] for j in listed["items"]] == [job["id"]]


def test_create_requires_current_upload_consent(
    api: TestClient, owner: dict, provider: ScriptedProvider, queue: RecordingQueue
) -> None:
    res = api.post(
        "/api/v1/me/consents",
        json={"consent_type": "ai_audio_upload", "granted": False, "document_version": "x"},
        headers=owner["headers"],
    )
    assert res.status_code == 201
    res = _create(api, owner)
    assert res.status_code == 403 and res.json()["error"]["code"] == "consent_required"


def test_broker_failure_marks_job_failed(
    api: TestClient, owner: dict, provider: ScriptedProvider, queue: RecordingQueue
) -> None:
    queue.broken = True
    res = _create(api, owner)
    assert res.status_code == 503 and res.json()["error"]["code"] == "queue_unavailable"
    jobs = api.get("/api/v1/ai/jobs", headers=owner["headers"]).json()["items"]
    assert jobs[0]["status"] == "failed" and jobs[0]["error_code"] == "queue_unavailable"


def test_pipeline_produces_a_proposal_and_settles_usage(
    api: TestClient,
    owner: dict,
    provider: ScriptedProvider,
    queue: RecordingQueue,
    storage: LocalStorage,
    factory: sessionmaker[Session],
    engine: Engine,
) -> None:
    job_id = _create(api, owner).json()["id"]
    outcome = run_job(uuid.UUID(job_id), factory, storage, provider, get_settings())
    assert outcome == "needs-review"
    job = api.get(f"/api/v1/ai/jobs/{job_id}", headers=owner["headers"]).json()
    assert job["status"] == "needs-review" and job["progress"] == 1.0
    assert job["billed_seconds"] == 2 and job["attempts"] == 1
    assert _usage(engine, job_id) == [("settled", 2)]
    with engine.connect() as c:
        payload, count, model = c.execute(
            text("select payload, item_count, model from public.ai_job_results where job_id = :j"), {"j": job_id}
        ).one()
    assert count == 2 and model == "scripted"
    assert payload["stages"]["transcription"]["status"] == "ok"
    assert payload["cues"][1]["needs_review"] is True and payload["cues"][0]["text"] == "안녕하세요"
    # Captions are untouched until the user applies the proposal.
    with engine.connect() as c:
        cues = c.execute(
            text(
                "select count(*) from public.caption_cues c join public.caption_tracks t on t.id = c.track_id "
                "where t.project_id = :p"
            ),
            {"p": owner["project"]},
        ).scalar()
    assert cues == 0
    # A redelivered task does nothing.
    assert run_job(uuid.UUID(job_id), factory, storage, provider, get_settings()) == "skipped"
    assert provider.calls == 1
    usage = api.get("/api/v1/ai/usage", headers=owner["headers"]).json()
    assert usage["settled_seconds"] >= 2 and usage["limit_seconds"] is None


def test_claim_waits_for_a_briefly_locked_job(
    api: TestClient,
    owner: dict,
    provider: ScriptedProvider,
    queue: RecordingQueue,
    storage: LocalStorage,
    factory: sessionmaker[Session],
    engine: Engine,
) -> None:
    """Regression: the API still holds the row lock (storing worker_task_id) when a fast worker
    picks the task up. The worker must wait, not skip the job and leave it queued forever."""
    job_id = _create(api, owner).json()["id"]
    lock = engine.connect()
    tx = lock.begin()
    lock.execute(text("select id from public.ai_jobs where id = :j for update"), {"j": job_id})
    timer = threading.Timer(0.5, tx.commit)
    timer.start()
    try:
        outcome = run_job(uuid.UUID(job_id), factory, storage, provider, get_settings())
    finally:
        timer.join()
        lock.close()
    assert outcome == "needs-review"


def test_result_endpoint_is_owner_only(
    api: TestClient,
    owner: dict,
    provider: ScriptedProvider,
    queue: RecordingQueue,
    storage: LocalStorage,
    factory: sessionmaker[Session],
    make_user,  # noqa: ANN001
) -> None:
    job_id = _create(api, owner).json()["id"]
    missing = api.get(f"/api/v1/ai/jobs/{job_id}/result", headers=owner["headers"])
    assert missing.status_code == 404  # no proposal yet
    run_job(uuid.UUID(job_id), factory, storage, provider, get_settings())
    res = api.get(f"/api/v1/ai/jobs/{job_id}/result", headers=owner["headers"])
    assert res.status_code == 200
    body = res.json()
    assert body["item_count"] == 2 and body["items"][0]["kind"] == "dialogue"
    assert body["applied_at"] is None and body["discarded_at"] is None
    other_uid, other_email = make_user("다른 사용자")
    assert api.get(f"/api/v1/ai/jobs/{job_id}/result", headers=auth(other_uid, other_email)).status_code == 404


def test_cancel_before_and_during_processing_releases_usage(
    api: TestClient,
    owner: dict,
    provider: ScriptedProvider,
    queue: RecordingQueue,
    storage: LocalStorage,
    factory: sessionmaker[Session],
    engine: Engine,
) -> None:
    job_id = _create(api, owner).json()["id"]
    res = api.post(f"/api/v1/ai/jobs/{job_id}/cancel", headers=owner["headers"])
    assert res.status_code == 200 and res.json()["status"] == "canceled"
    assert queue.revoked == ["task-1"]
    assert run_job(uuid.UUID(job_id), factory, storage, provider, get_settings()) == "skipped"
    assert api.post(f"/api/v1/ai/jobs/{job_id}/cancel", headers=owner["headers"]).status_code == 409

    # Retry, then cancel while the provider is running.
    res = api.post(f"/api/v1/ai/jobs/{job_id}/retry", headers=owner["headers"])
    assert res.status_code == 200 and res.json()["status"] == "queued"

    class CancelMidway(ScriptedProvider):
        def transcribe(self, audio: Path, language: str, on_progress) -> Transcript:  # noqa: ANN001
            on_progress(0.3)
            api.post(f"/api/v1/ai/jobs/{job_id}/cancel", headers=owner["headers"])
            on_progress(0.4)
            raise AssertionError("cancellation was not noticed")

    assert run_job(uuid.UUID(job_id), factory, storage, CancelMidway(), get_settings()) == "canceled"
    job = api.get(f"/api/v1/ai/jobs/{job_id}", headers=owner["headers"]).json()
    assert job["status"] == "canceled" and job["progress"] is None
    assert _usage(engine, job_id) == [("released", 2)]


def test_transient_errors_retry_then_fail_and_quota_is_enforced(
    api: TestClient,
    owner: dict,
    queue: RecordingQueue,
    storage: LocalStorage,
    factory: sessionmaker[Session],
    engine: Engine,
    app: FastAPI,
) -> None:
    flaky = ScriptedProvider(fail=ProviderTransientError())
    app.dependency_overrides[provider_dep] = lambda: flaky
    job_id = uuid.UUID(_create(api, owner).json()["id"])
    settings = get_settings()
    assert run_job(job_id, factory, storage, flaky, settings) == "retry"
    assert api.get(f"/api/v1/ai/jobs/{job_id}", headers=owner["headers"]).json()["status"] == "queued"
    assert run_job(job_id, factory, storage, flaky, settings) == "retry"
    assert run_job(job_id, factory, storage, flaky, settings) == "failed"  # max_attempts = 3
    job = api.get(f"/api/v1/ai/jobs/{job_id}", headers=owner["headers"]).json()
    assert job["status"] == "failed" and job["error_code"] == "ai_retry_exhausted" and job["attempts"] == 3
    assert _usage(engine, str(job_id)) == [("released", 2)]
    res = api.post(f"/api/v1/ai/jobs/{job_id}/retry", headers=owner["headers"])
    assert res.status_code == 409 and res.json()["error"]["code"] == "retry_limit"

    # Over the monthly limit: failed with quota_exceeded, nothing charged.
    good = ScriptedProvider()
    app.dependency_overrides[provider_dep] = lambda: good
    job2 = uuid.UUID(_create(api, owner).json()["id"])
    tight = settings.model_copy(update={"ai_monthly_limit_seconds": 1})
    assert run_job(job2, factory, storage, good, tight) == "failed"
    job = api.get(f"/api/v1/ai/jobs/{job2}", headers=owner["headers"]).json()
    assert job["error_code"] == "quota_exceeded" and good.calls == 0
    assert _usage(engine, str(job2)) == []


def test_unreadable_media_fails_cleanly(
    api: TestClient,
    owner: dict,
    provider: ScriptedProvider,
    queue: RecordingQueue,
    storage: LocalStorage,
    factory: sessionmaker[Session],
) -> None:
    job_id = uuid.UUID(_create(api, owner).json()["id"])
    with factory() as db:
        key = db.execute(
            text("select storage_path from public.media_assets where id = :m"), {"m": owner["media"]}
        ).scalar()
    storage.local_path(key).write_bytes(b"RIFF\x00\x00\x00\x00WAVE" + b"\x00" * 30)  # type: ignore[union-attr]
    assert run_job(job_id, factory, storage, provider, get_settings()) == "failed"
    job = api.get(f"/api/v1/ai/jobs/{job_id}", headers=owner["headers"]).json()
    assert job["error_code"] in {"audio_extract_failed", "no_audio_stream"} and job["error_message"]


def test_media_over_the_length_limit_fails_without_usage(
    api: TestClient,
    owner: dict,
    provider: ScriptedProvider,
    queue: RecordingQueue,
    storage: LocalStorage,
    factory: sessionmaker[Session],
    engine: Engine,
) -> None:
    assert api.get("/api/v1/ai/status", headers=owner["headers"]).json()["max_media_seconds"] == 30 * 60
    job_id = uuid.UUID(_create(api, owner).json()["id"])
    short_limit = get_settings().model_copy(update={"ai_max_media_seconds": 1})  # the test file is 2 s long
    assert run_job(job_id, factory, storage, provider, short_limit) == "failed"
    job = api.get(f"/api/v1/ai/jobs/{job_id}", headers=owner["headers"]).json()
    assert job["error_code"] == "media_too_long" and "이하의 파일" in job["error_message"]
    assert provider.calls == 0 and _usage(engine, str(job_id)) == []  # nothing reserved, nothing settled
    assert api.get(f"/api/v1/ai/jobs/{job_id}/result", headers=owner["headers"]).status_code == 404


def test_stale_jobs_are_requeued_then_failed(
    api: TestClient, owner: dict, provider: ScriptedProvider, queue: RecordingQueue, factory: sessionmaker[Session]
) -> None:
    job_id = uuid.UUID(_create(api, owner).json()["id"])
    with factory() as db:
        assert ai_jobs.claim(db, job_id) is not None
        db.commit()
    later = datetime.now(UTC) + timedelta(hours=1)
    with factory() as db:
        requeue, failed = ai_jobs.recover_stale(db, timedelta(minutes=15), now=later)
        db.commit()
    assert job_id in requeue and failed == 0
    with factory() as db:
        db.execute(text("update public.ai_jobs set attempts = max_attempts where id = :j"), {"j": job_id})
        assert ai_jobs.claim(db, job_id) is not None  # attempts now above max
        db.commit()
    with factory() as db:
        requeue, failed = ai_jobs.recover_stale(db, timedelta(minutes=15), now=later)
        db.commit()
    assert job_id not in requeue and failed >= 1
    job = api.get(f"/api/v1/ai/jobs/{job_id}", headers=owner["headers"]).json()
    assert job["status"] == "failed" and job["error_code"] == "worker_lost"


def test_long_queued_jobs_are_checked_once_per_period(
    api: TestClient, owner: dict, provider: ScriptedProvider, queue: RecordingQueue, factory: sessionmaker[Session]
) -> None:
    job_id = uuid.UUID(_create(api, owner).json()["id"])
    period = timedelta(minutes=15)
    now = datetime.now(UTC)
    with factory() as db:
        assert job_id not in ai_jobs.find_long_queued(db, period, now=now)  # just created: waiting normally
        db.commit()
    later = now + timedelta(minutes=20)
    with factory() as db:
        assert job_id in ai_jobs.find_long_queued(db, period, now=later)
        db.commit()
    with factory() as db:  # stamped: a second run in the same period leaves it alone
        assert job_id not in ai_jobs.find_long_queued(db, period, now=later + timedelta(minutes=5))
        assert job_id in ai_jobs.find_long_queued(db, period, now=later + timedelta(minutes=16))
        db.commit()
    with factory() as db:  # running jobs are recover_stale's business, never resent from here
        assert ai_jobs.claim(db, job_id) is not None
        db.commit()
    with factory() as db:
        assert job_id not in ai_jobs.find_long_queued(db, period, now=later + timedelta(hours=2))
        # a dead worker's job goes back to the queue, counted as freshly queued
        requeue, _ = ai_jobs.recover_stale(db, period, now=later + timedelta(hours=2))
        assert job_id in requeue
        assert job_id not in ai_jobs.find_long_queued(db, period, now=later + timedelta(hours=2))
        db.commit()


def test_recover_stale_resends_only_jobs_whose_message_was_lost(
    api: TestClient,
    owner: dict,
    provider: ScriptedProvider,
    queue: RecordingQueue,
    storage: LocalStorage,
    factory: sessionmaker[Session],
    wav_bytes: bytes,
    engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.workers import ai_tasks
    from tests.test_recover_queued import FakeRedis, broker_message

    lost = uuid.UUID(_create(api, owner).json()["id"])
    # a second project's job whose message is still waiting in the broker
    pid = api.post("/api/v1/projects", json={"title": "두 번째"}, headers=owner["headers"]).json()["id"]
    media = api.post(
        f"/api/v1/projects/{pid}/media", params={"kind": "audio", "filename": "tone.wav"}, content=wav_bytes,
        headers={**owner["headers"], "Content-Type": "audio/wav"},
    ).json()["id"]  # fmt: skip
    waiting = uuid.UUID(api.post(
        f"/api/v1/projects/{pid}/ai/jobs", json={"media_id": media, "features": ["transcription"],
                                                 "source_language": "ko"}, headers=owner["headers"],
    ).json()["id"])  # fmt: skip
    with factory() as db:  # both have been queued for an hour
        db.execute(text("update public.ai_jobs set heartbeat_at = now() - interval '1 hour' where id in (:a, :b)"),
                   {"a": lost, "b": waiting})  # fmt: skip
        db.commit()

    r = FakeRedis()
    r.lists["celery"] = [broker_message("ai.process_job", str(waiting))]
    sent: list[str] = []

    class _Result:
        def __init__(self, n: int) -> None:
            self.id = f"resent-{n}"

    monkeypatch.setattr(ai_tasks, "redis_client", lambda: r)
    monkeypatch.setattr(ai_tasks, "get_session_factory", lambda: factory)
    monkeypatch.setattr(ai_tasks.process_job, "delay", lambda job: sent.append(job) or _Result(len(sent)))

    first = ai_tasks.recover_stale_jobs.run()
    assert sent == [str(lost)] and first["resent"] == 1
    with factory() as db:
        task_id = db.execute(text("select worker_task_id from public.ai_jobs where id = :j"), {"j": lost}).scalar()
    assert task_id == "resent-1"
    assert ai_tasks.recover_stale_jobs.run()["resent"] == 0  # stamped: not resent again right away
    assert sent == [str(lost)]

    # the resent message and a late copy of the old one: the job still runs once and is charged once
    assert run_job(lost, factory, storage, provider, get_settings()) == "needs-review"
    assert run_job(lost, factory, storage, provider, get_settings()) == "skipped"
    assert provider.calls == 1
    usage_rows = _usage(engine, str(lost))
    assert len(usage_rows) == 1 and usage_rows[0][0] == "settled"


def test_media_used_by_an_active_job_is_protected(
    api: TestClient,
    owner: dict,
    provider: ScriptedProvider,
    queue: RecordingQueue,
    storage: LocalStorage,
    factory: sessionmaker[Session],
) -> None:
    job_id = _create(api, owner).json()["id"]
    res = api.delete(f"/api/v1/media/{owner['media']}", headers=owner["headers"])
    assert res.status_code == 409 and res.json()["error"]["code"] == "media_in_use"

    later = datetime.now(UTC) + timedelta(days=8)
    with factory() as db:
        result = media_service.purge_expired(db, storage, now=later)
        db.commit()
    assert result.protected >= 1
    with factory() as db:
        status = db.execute(
            text("select status from public.media_assets where id = :m"), {"m": owner["media"]}
        ).scalar()
    assert status == "verified"

    # Once the job ends, the file is purged on the next run.
    api.post(f"/api/v1/ai/jobs/{job_id}/cancel", headers=owner["headers"])
    with factory() as db:
        result = media_service.purge_expired(db, storage, now=later)
        db.commit()
    with factory() as db:
        status = db.execute(
            text("select status from public.media_assets where id = :m"), {"m": owner["media"]}
        ).scalar()
    assert status == "deleted" and result.purged >= 1


# --- speaker diarization stage ---
class WordProvider(ScriptedProvider):
    """Two sentences with word timestamps, as the real Whisper provider returns them."""

    def transcribe(self, audio: Path, language: str, on_progress) -> Transcript:  # noqa: ANN001
        self.calls += 1
        on_progress(1.0)
        w1 = (Word(0.0, 0.4, " 안녕", 0.9), Word(0.4, 0.9, " 하세요.", 0.9))
        w2 = (Word(1.0, 1.4, " 반갑", 0.9), Word(1.4, 1.9, " 습니다.", 0.9))
        return Transcript(
            "ko", [Segment(0.0, 0.9, "안녕 하세요.", words=w1), Segment(1.0, 1.9, "반갑 습니다.", words=w2)]
        )


class ScriptedDiarizer:
    name = "test-diarizer"
    model = "scripted"

    def __init__(self, turns: list[SpeakerTurn] | None = None, fail: Exception | None = None) -> None:
        self._turns = turns or []
        self._fail = fail

    def available(self) -> bool:
        return True

    def diarize(self, audio: Path, on_progress) -> list[SpeakerTurn]:  # noqa: ANN001
        on_progress(0.5)
        if self._fail:
            raise self._fail
        return self._turns


def _with_diarizer(app: FastAPI, diarizer: ScriptedDiarizer) -> None:
    app.dependency_overrides[diarizer_dep] = lambda: diarizer


def test_diarization_labels_speakers(
    app: FastAPI, api: TestClient, owner: dict, queue: RecordingQueue, storage: LocalStorage,
    factory: sessionmaker[Session], engine: Engine,
) -> None:  # fmt: skip
    provider = WordProvider()
    app.dependency_overrides[provider_dep] = lambda: provider
    diarizer = ScriptedDiarizer([SpeakerTurn(0.0, 0.95, 4), SpeakerTurn(0.95, 2.0, 1)])
    _with_diarizer(app, diarizer)
    status = api.get("/api/v1/ai/status", headers=owner["headers"]).json()
    assert {f["id"]: f["ready"] for f in status["features"]}["diarization"] is True
    job_id = _create(api, owner, features=["transcription", "diarization"]).json()["id"]
    assert run_job(uuid.UUID(job_id), factory, storage, provider, get_settings(), diarizer) == "needs-review"
    result = api.get(f"/api/v1/ai/jobs/{job_id}/result", headers=owner["headers"]).json()
    assert [c["speaker"] for c in result["items"]] == ["SPEAKER_01", "SPEAKER_02"]
    assert result["partial"] is False and result["stages"]["diarization"]["speakers"] == 2
    assert sorted(_usage(engine, job_id)) == [("settled", 2), ("settled", 2)]


def test_diarization_failure_keeps_speech_and_releases_its_usage(
    app: FastAPI, api: TestClient, owner: dict, queue: RecordingQueue, storage: LocalStorage,
    factory: sessionmaker[Session], engine: Engine,
) -> None:  # fmt: skip
    provider = WordProvider()
    app.dependency_overrides[provider_dep] = lambda: provider
    diarizer = ScriptedDiarizer(fail=RuntimeError("model crashed"))
    _with_diarizer(app, diarizer)
    job_id = _create(api, owner, features=["transcription", "diarization"]).json()["id"]
    assert run_job(uuid.UUID(job_id), factory, storage, provider, get_settings(), diarizer) == "needs-review"
    result = api.get(f"/api/v1/ai/jobs/{job_id}/result", headers=owner["headers"]).json()
    assert result["partial"] is True and result["item_count"] == 2
    assert [c["text"] for c in result["items"]] == ["안녕 하세요.", "반갑 습니다."]
    assert all(c["speaker"] is None for c in result["items"])
    assert result["stages"]["diarization"]["error_code"] == "diarization_failed"
    assert result["stages"]["transcription"]["status"] == "ok"
    with engine.connect() as c:
        rows = dict(
            c.execute(text("select feature, status from public.usage_records where job_id = :j"), {"j": job_id}).all()
        )
    assert rows == {"transcription": "settled", "diarization": "released"}


def test_diarization_request_rules(app: FastAPI, api: TestClient, owner: dict, provider: ScriptedProvider,
                                   queue: RecordingQueue) -> None:  # fmt: skip
    # No diarization model installed -> not offered.
    res = _create(api, owner, features=["transcription", "diarization"])
    assert res.status_code == 422 and res.json()["error"]["code"] == "feature_not_ready"
    _with_diarizer(app, ScriptedDiarizer())
    res = _create(api, owner, features=["diarization"])
    assert res.status_code == 422 and res.json()["error"]["code"] == "feature_requires_transcription"


# --- sound-event stage ---
class ScriptedSound:
    name = "test-sound"
    model = "scripted-ced"

    version = "test"

    def __init__(self, fail: Exception | None = None) -> None:
        self._fail = fail
        self.analyze_calls = 0

    def available(self) -> bool:
        return True

    def analyze(self, audio: Path, on_progress) -> Tagging:  # noqa: ANN001
        self.analyze_calls += 1
        on_progress(0.5)
        if self._fail:
            raise self._fail
        # 9 windows of 2 s every 0.5 s over 6 s: music all along, speech in the first half.
        rows = [[0.8, 0.6 if w < 5 else 0.0] for w in range(9)]
        return Tagging(rows, ["Music", "Speech"], 2.0, 0.5, 6.0)

    def events(self, tagging: Tagging) -> list[SoundEvent]:  # noqa: ARG002
        return [
            SoundEvent(0.5, 1.5, "applause", "박수 소리", "applause", "Applause", 0.9, False),
            SoundEvent(1.2, 1.6, "door", "문 소리", "door", "Door", 0.3, True),
        ]

    def detect(self, audio: Path, on_progress) -> list[SoundEvent]:  # noqa: ANN001
        return self.events(self.analyze(audio, on_progress))


class BrokenMusic(MusicDetector):
    def segments(self, tagging: Tagging) -> list[MusicSegment]:
        raise RuntimeError("post-processing bug")


def _with_sound(app: FastAPI, sound: ScriptedSound, music: MusicDetector | None = None) -> MusicDetector:
    music = music or MusicDetector(sound)  # type: ignore[arg-type]
    app.dependency_overrides[sound_dep] = lambda: sound
    app.dependency_overrides[music_dep] = lambda: music
    return music


def test_sound_events_become_effect_cues(
    app: FastAPI, api: TestClient, owner: dict, queue: RecordingQueue, storage: LocalStorage,
    factory: sessionmaker[Session], engine: Engine,
) -> None:  # fmt: skip
    provider = WordProvider()
    app.dependency_overrides[provider_dep] = lambda: provider
    sound = ScriptedSound()
    _with_sound(app, sound)
    status = api.get("/api/v1/ai/status", headers=owner["headers"]).json()
    assert {f["id"]: f["ready"] for f in status["features"]}["sound-description"] is True
    job_id = _create(api, owner, features=["transcription", "sound-description"]).json()["id"]
    assert run_job(uuid.UUID(job_id), factory, storage, provider, get_settings(), None, sound) == "needs-review"
    res = api.get(f"/api/v1/ai/jobs/{job_id}/result", headers=owner["headers"]).json()
    kinds = [(c["kind"], c["text"]) for c in res["items"]]
    assert kinds == [("dialogue", "안녕 하세요."), ("effect", "박수 소리"), ("dialogue", "반갑 습니다."),
                     ("effect", "문 소리")]  # fmt: skip
    door = res["items"][3]
    assert door["needs_review"] is True and door["source_class"] == "Door" and door["labels"]["en"] == "door"
    assert res["partial"] is False and res["stages"]["sound-description"]["events"] == 2
    assert sorted(_usage(engine, job_id)) == [("settled", 2), ("settled", 2)]


def test_sound_failure_keeps_speech_and_releases_its_usage(
    app: FastAPI, api: TestClient, owner: dict, queue: RecordingQueue, storage: LocalStorage,
    factory: sessionmaker[Session], engine: Engine,
) -> None:  # fmt: skip
    provider = WordProvider()
    app.dependency_overrides[provider_dep] = lambda: provider
    sound = ScriptedSound(fail=RuntimeError("model crashed"))
    _with_sound(app, sound)
    job_id = _create(api, owner, features=["transcription", "sound-description"]).json()["id"]
    assert run_job(uuid.UUID(job_id), factory, storage, provider, get_settings(), None, sound) == "needs-review"
    res = api.get(f"/api/v1/ai/jobs/{job_id}/result", headers=owner["headers"]).json()
    assert res["partial"] is True and [c["kind"] for c in res["items"]] == ["dialogue", "dialogue"]
    assert res["stages"]["sound-description"]["error_code"] == "sound_detection_failed"
    with engine.connect() as c:
        rows = dict(
            c.execute(text("select feature, status from public.usage_records where job_id = :j"), {"j": job_id}).all()
        )
    assert rows == {"transcription": "settled", "sound-description": "released"}


def test_effects_only_job_skips_speech_recognition(
    app: FastAPI, api: TestClient, owner: dict, queue: RecordingQueue, storage: LocalStorage,
    factory: sessionmaker[Session],
) -> None:  # fmt: skip
    provider = WordProvider()
    app.dependency_overrides[provider_dep] = lambda: provider
    sound = ScriptedSound()
    _with_sound(app, sound)
    job_id = _create(api, owner, features=["sound-description"]).json()["id"]
    assert run_job(uuid.UUID(job_id), factory, storage, provider, get_settings(), None, sound) == "needs-review"
    assert provider.calls == 0
    res = api.get(f"/api/v1/ai/jobs/{job_id}/result", headers=owner["headers"]).json()
    assert [c["kind"] for c in res["items"]] == ["effect", "effect"] and "transcription" not in res["stages"]


# --- music stage (same tagging run as sound events) ---
def test_music_and_effects_share_one_tagging_run(
    app: FastAPI, api: TestClient, owner: dict, queue: RecordingQueue, storage: LocalStorage,
    factory: sessionmaker[Session], engine: Engine,
) -> None:  # fmt: skip
    provider = WordProvider()
    app.dependency_overrides[provider_dep] = lambda: provider
    sound = ScriptedSound()
    music = _with_sound(app, sound)
    status = api.get("/api/v1/ai/status", headers=owner["headers"]).json()
    assert {f["id"]: f["ready"] for f in status["features"]}["music-description"] is True
    feats = ["transcription", "sound-description", "music-description"]
    job_id = _create(api, owner, features=feats).json()["id"]
    outcome = run_job(uuid.UUID(job_id), factory, storage, provider, get_settings(), None, sound, music)
    assert outcome == "needs-review" and sound.analyze_calls == 1
    res = api.get(f"/api/v1/ai/jobs/{job_id}/result", headers=owner["headers"]).json()
    kinds = [c["kind"] for c in res["items"]]
    assert kinds.count("dialogue") == 2 and kinds.count("effect") == 2 and kinds.count("music") == 1
    m = next(c for c in res["items"] if c["kind"] == "music")
    assert (m["start"], m["end"], m["text"], m["music_key"], m["source"]) == (0.0, 6.0, "음악이 흐름", "music",
                                                                              "music-detection")  # fmt: skip
    assert m["labels"] == {"ko": "음악이 흐름", "en": "Music playing"} and m["markers"]["end"]["ko"] == "음악 종료"
    assert m["confidence"] == 0.8 and m["needs_review"] is False and m["background_candidate"] is True
    assert m["model"] == "scripted-ced" and m["model_version"] == "test" and m["source_class"] == "Music"
    st = res["stages"]
    assert st["music-description"]["status"] == "ok" and st["music-description"]["shared_tagging"] is True
    assert st["sound-description"]["events"] == 2 and res["partial"] is False
    assert sorted(_usage(engine, job_id)) == [("settled", 2)] * 3


def test_music_failure_keeps_speech_and_effects(
    app: FastAPI, api: TestClient, owner: dict, queue: RecordingQueue, storage: LocalStorage,
    factory: sessionmaker[Session], engine: Engine,
) -> None:  # fmt: skip
    provider = WordProvider()
    app.dependency_overrides[provider_dep] = lambda: provider
    sound = ScriptedSound()
    music = _with_sound(app, sound, BrokenMusic(sound))  # type: ignore[arg-type]
    feats = ["transcription", "sound-description", "music-description"]
    job_id = _create(api, owner, features=feats).json()["id"]
    assert run_job(uuid.UUID(job_id), factory, storage, provider, get_settings(), None, sound, music) == "needs-review"
    res = api.get(f"/api/v1/ai/jobs/{job_id}/result", headers=owner["headers"]).json()
    assert res["partial"] is True and sorted({c["kind"] for c in res["items"]}) == ["dialogue", "effect"]
    assert res["stages"]["music-description"]["error_code"] == "music_detection_failed"
    assert res["stages"]["sound-description"]["status"] == "ok"
    with engine.connect() as c:
        rows = dict(
            c.execute(text("select feature, status from public.usage_records where job_id = :j"), {"j": job_id}).all()
        )
    assert rows == {"transcription": "settled", "sound-description": "settled", "music-description": "released"}


def test_tagging_failure_fails_sound_and_music_but_keeps_speech(
    app: FastAPI, api: TestClient, owner: dict, queue: RecordingQueue, storage: LocalStorage,
    factory: sessionmaker[Session], engine: Engine,
) -> None:  # fmt: skip
    provider = WordProvider()
    app.dependency_overrides[provider_dep] = lambda: provider
    sound = ScriptedSound(fail=RuntimeError("model file missing"))
    music = _with_sound(app, sound)
    feats = ["transcription", "sound-description", "music-description"]
    job_id = _create(api, owner, features=feats).json()["id"]
    assert run_job(uuid.UUID(job_id), factory, storage, provider, get_settings(), None, sound, music) == "needs-review"
    res = api.get(f"/api/v1/ai/jobs/{job_id}/result", headers=owner["headers"]).json()
    assert res["partial"] is True and [c["kind"] for c in res["items"]] == ["dialogue", "dialogue"]
    assert res["stages"]["sound-description"]["error_code"] == "sound_detection_failed"
    assert res["stages"]["music-description"]["error_code"] == "music_detection_failed"
    assert sound.analyze_calls == 1
    with engine.connect() as c:
        rows = dict(
            c.execute(text("select feature, status from public.usage_records where job_id = :j"), {"j": job_id}).all()
        )
    assert rows == {"transcription": "settled", "sound-description": "released", "music-description": "released"}


def test_music_only_job_skips_speech_recognition(
    app: FastAPI, api: TestClient, owner: dict, queue: RecordingQueue, storage: LocalStorage,
    factory: sessionmaker[Session],
) -> None:  # fmt: skip
    provider = WordProvider()
    app.dependency_overrides[provider_dep] = lambda: provider
    sound = ScriptedSound()
    music = _with_sound(app, sound)
    job_id = _create(api, owner, features=["music-description"]).json()["id"]
    assert run_job(uuid.UUID(job_id), factory, storage, provider, get_settings(), None, sound, music) == "needs-review"
    assert provider.calls == 0 and sound.analyze_calls == 1
    res = api.get(f"/api/v1/ai/jobs/{job_id}/result", headers=owner["headers"]).json()
    assert [c["kind"] for c in res["items"]] == ["music"] and set(res["stages"]) == {"music-description", "captions"}
    assert res["stages"]["music-description"]["seconds"] >= 0


def test_music_not_offered_without_the_sound_model(
    app: FastAPI, api: TestClient, owner: dict, queue: RecordingQueue, storage: LocalStorage,
) -> None:  # fmt: skip
    from app.ai.sound_events import NoSoundDetection

    provider = WordProvider()
    app.dependency_overrides[provider_dep] = lambda: provider
    _with_sound(app, NoSoundDetection())  # type: ignore[arg-type]
    res = _create(api, owner, features=["transcription", "music-description"])
    assert res.status_code == 422 and res.json()["error"]["code"] == "feature_not_ready"


# --- CC caption fusion (STEP 05) ---
def test_result_has_fused_captions_quality_and_summary(
    app: FastAPI, api: TestClient, owner: dict, queue: RecordingQueue, storage: LocalStorage,
    factory: sessionmaker[Session], engine: Engine,
) -> None:  # fmt: skip
    provider = WordProvider()
    app.dependency_overrides[provider_dep] = lambda: provider
    sound = ScriptedSound()
    music = _with_sound(app, sound)
    feats = ["transcription", "sound-description", "music-description"]
    job_id = _create(api, owner, features=feats).json()["id"]
    assert run_job(uuid.UUID(job_id), factory, storage, provider, get_settings(), None, sound, music) == "needs-review"
    job = api.get(f"/api/v1/ai/jobs/{job_id}", headers=owner["headers"]).json()
    assert job["stage"] is None and job["status"] == "needs-review"
    res = api.get(f"/api/v1/ai/jobs/{job_id}/result", headers=owner["headers"]).json()
    caps = res["captions"]
    assert [c["kind"] for c in caps].count("dialogue") == 2 and res["item_count"] == len(res["items"]) == 5
    assert all(c["id"].startswith("ai-") and c["track_id"] is None and "issues" in c for c in caps)
    assert [c["display_text"] for c in caps if c["kind"] == "effect"] == ["[박수 소리]", "[문 소리]"]
    assert res["stages"]["captions"]["status"] == "ok" and res["partial"] is False
    summary = res["summary"]
    assert summary["result"] == "complete" and summary["total"] == len(caps) and summary["effect"] == 2
    assert summary["music"] >= 1 and summary["failed_stages"] == []
    assert res["quality"]["counts"]["review"] >= 1  # the weak door sound
    # Raw stage output is stored next to the fused captions, never replaced.
    with engine.connect() as c:
        payload = c.execute(text("select payload from public.ai_job_results where job_id = :j"), {"j": job_id}).scalar()
    assert set(payload) == {"cues", "stages", "captions", "quality", "summary"}


def test_every_requested_stage_failing_fails_the_job(
    app: FastAPI, api: TestClient, owner: dict, queue: RecordingQueue, storage: LocalStorage,
    factory: sessionmaker[Session], engine: Engine,
) -> None:  # fmt: skip
    provider = WordProvider()
    app.dependency_overrides[provider_dep] = lambda: provider
    sound = ScriptedSound(fail=RuntimeError("model file missing"))
    music = _with_sound(app, sound)
    job_id = _create(api, owner, features=["sound-description", "music-description"]).json()["id"]
    assert run_job(uuid.UUID(job_id), factory, storage, provider, get_settings(), None, sound, music) == "failed"
    job = api.get(f"/api/v1/ai/jobs/{job_id}", headers=owner["headers"]).json()
    assert job["status"] == "failed" and job["error_code"] == "sound_detection_failed" and job["error_message"]
    assert _usage(engine, job_id) and all(s == "released" for s, _ in _usage(engine, job_id))


def test_results_saved_before_fusion_still_read(
    app: FastAPI, api: TestClient, owner: dict, queue: RecordingQueue, storage: LocalStorage,
    factory: sessionmaker[Session], engine: Engine,
) -> None:  # fmt: skip
    provider = WordProvider()
    app.dependency_overrides[provider_dep] = lambda: provider
    job_id = _create(api, owner).json()["id"]
    assert run_job(uuid.UUID(job_id), factory, storage, provider, get_settings()) == "needs-review"
    with engine.begin() as c:  # shape stored by STEP 01-04
        c.execute(text("update public.ai_job_results set payload = payload - 'captions' - 'quality' - 'summary' "
                       "where job_id = :j"), {"j": job_id})  # fmt: skip
    res = api.get(f"/api/v1/ai/jobs/{job_id}/result", headers=owner["headers"]).json()
    assert res["captions"] == [] and res["summary"] is None and len(res["items"]) == 2


# --- review decisions (STEP 06) ---
def _reviewable_job(app: FastAPI, api: TestClient, owner: dict, storage: LocalStorage,
                    factory: sessionmaker[Session]) -> tuple[str, list[str]]:  # fmt: skip
    provider = WordProvider()
    app.dependency_overrides[provider_dep] = lambda: provider
    sound = ScriptedSound()
    music = _with_sound(app, sound)
    job_id = _create(api, owner, features=["transcription", "sound-description", "music-description"]).json()["id"]
    assert run_job(uuid.UUID(job_id), factory, storage, provider, get_settings(), None, sound, music) == "needs-review"
    ids = [c["id"] for c in api.get(f"/api/v1/ai/jobs/{job_id}/result", headers=owner["headers"]).json()["captions"]]
    return job_id, ids


def test_review_decisions_are_recorded_and_complete_the_job(
    app: FastAPI, api: TestClient, owner: dict, queue: RecordingQueue, storage: LocalStorage,
    factory: sessionmaker[Session],
) -> None:  # fmt: skip
    job_id, ids = _reviewable_job(app, api, owner, storage, factory)
    url, h = f"/api/v1/ai/jobs/{job_id}/result/decisions", owner["headers"]
    res = api.post(url, json={"applied": ids[:2]}, headers=h)
    assert res.status_code == 200 and res.json()["review"] == {"applied": ids[:2], "discarded": []}
    assert res.json()["applied_at"] is not None
    # A second tab adds its own decision; both survive. Repeating an apply changes nothing.
    res = api.post(url, json={"discarded": [ids[2]], "applied": [ids[0]]}, headers=h)
    assert res.json()["review"] == {"applied": ids[:2], "discarded": [ids[2]]}
    assert api.get(f"/api/v1/ai/jobs/{job_id}", headers=h).json()["status"] == "needs-review"
    res = api.post(url, json={"applied": ids[3:]}, headers=h)
    assert api.get(f"/api/v1/ai/jobs/{job_id}", headers=h).json()["status"] == "completed"
    # Bringing a discarded caption back reopens the review.
    res = api.post(url, json={"reset": [ids[2]]}, headers=h)
    assert ids[2] not in res.json()["review"]["discarded"]
    assert api.get(f"/api/v1/ai/jobs/{job_id}", headers=h).json()["status"] == "needs-review"


def test_review_decisions_validate_ids_owner_and_body(
    app: FastAPI, api: TestClient, owner: dict, queue: RecordingQueue, storage: LocalStorage,
    factory: sessionmaker[Session], make_user,  # noqa: ANN001
) -> None:  # fmt: skip
    job_id, ids = _reviewable_job(app, api, owner, storage, factory)
    url = f"/api/v1/ai/jobs/{job_id}/result/decisions"
    res = api.post(url, json={"applied": ["ai-not-a-caption"]}, headers=owner["headers"])
    assert res.status_code == 422 and res.json()["error"]["code"] == "unknown_caption"
    other_uid, other_email = make_user("다른 사용자")
    res = api.post(url, json={"applied": ids[:1]}, headers=auth(other_uid, other_email))
    assert res.status_code == 404
    assert api.post(url, json={"applied": ids[:1], "extra": 1}, headers=owner["headers"]).status_code == 422


def test_review_decisions_need_a_finished_job(
    app: FastAPI, api: TestClient, owner: dict, queue: RecordingQueue, storage: LocalStorage,
) -> None:  # fmt: skip
    app.dependency_overrides[provider_dep] = lambda: WordProvider()
    job_id = _create(api, owner).json()["id"]
    res = api.post(f"/api/v1/ai/jobs/{job_id}/result/decisions", json={"applied": []}, headers=owner["headers"])
    assert res.status_code == 409 and res.json()["error"]["code"] == "result_not_ready"


def test_usage_month_boundary_and_concurrent_reservations(
    api: TestClient, owner: dict, provider: ScriptedProvider, queue: RecordingQueue, factory: sessionmaker[Session]
) -> None:
    jobs = []
    for _ in range(3):
        job_id = _create(api, owner).json()["id"]
        assert api.post(f"/api/v1/ai/jobs/{job_id}/cancel", headers=owner["headers"]).status_code == 200
        jobs.append(uuid.UUID(job_id))
    uid = uuid.UUID(str(owner["uid"]))
    jan_end = datetime(2027, 1, 31, 23, 59, 59, tzinfo=UTC)
    feb = datetime(2027, 2, 1, 0, 0, 1, tzinfo=UTC)
    # Reserved on the last second of January, settled in February: charged to January.
    with factory() as db:
        usage.reserve(db, uid, jobs[0], ["transcription"], 50, 60, now=jan_end)
        db.commit()
    with factory() as db:
        assert usage.settle(db, jobs[0], now=feb) == 1
        db.commit()
    with factory() as db:
        assert usage.monthly_usage(db, uid, 60, now=jan_end).settled_seconds == 50
        assert usage.monthly_usage(db, uid, 60, now=feb).settled_seconds == 0

    # Two jobs reserving at the same moment in February: only one fits under the limit.
    outcomes: list[str] = []
    gate = threading.Barrier(2)

    def reserve(job: uuid.UUID) -> None:
        with factory() as db:
            gate.wait()
            try:
                usage.reserve(db, uid, job, ["transcription"], 40, 60, now=feb)
                time.sleep(0.2)  # hold the transaction (and the per-user lock) a moment
                db.commit()
                outcomes.append("reserved")
            except usage.QuotaExceededError:
                db.rollback()
                outcomes.append("quota")

    threads = [threading.Thread(target=reserve, args=(j,)) for j in jobs[1:]]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(outcomes) == ["quota", "reserved"]
    with factory() as db:
        assert usage.monthly_usage(db, uid, 60, now=feb).reserved_seconds == 40
