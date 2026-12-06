"""CHECK / UNIQUE / FK rules protect data even if the API has a bug."""

import uuid

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from tests.db.conftest import create_user, make_cue, make_project, make_track


@pytest.fixture
def owner(conn: Connection) -> uuid.UUID:
    return create_user(conn)


@pytest.fixture
def track(conn: Connection, owner: uuid.UUID) -> uuid.UUID:
    return make_track(conn, make_project(conn, owner), owner)


def _fails(conn: Connection, fn, exc: type[Exception] = IntegrityError) -> None:  # noqa: ANN001
    sp = conn.begin_nested()
    with pytest.raises(exc):
        fn()
    sp.rollback()


@pytest.mark.parametrize(
    "values",
    [
        {"start_ms": -1},
        {"start_ms": 1000, "end_ms": 1000},
        {"start_ms": 2000, "end_ms": 1000},
        {"kind": "narration"},
        {"speaker": "가" * 21},
        {"speaker": ""},
        {"text": "a" * 2001},
    ],
)
def test_invalid_cues_are_rejected(conn: Connection, owner: uuid.UUID, track: uuid.UUID, values: dict) -> None:
    _fails(conn, lambda: make_cue(conn, track, owner, **values))


def test_valid_cue_kinds_and_text_without_markers(conn: Connection, owner: uuid.UUID, track: uuid.UUID) -> None:
    make_cue(conn, track, owner, "c1", kind="dialogue", speaker="화자 1", text="안녕하세요.")
    make_cue(conn, track, owner, "c2", kind="effect", start_ms=1500, end_ms=2500, text="문 닫히는 소리")
    make_cue(conn, track, owner, "c3", kind="music", start_ms=0, end_ms=5000, text="긴장감 있는 음악")
    count = conn.execute(text("select count(*) from public.caption_cues where track_id = :t"), {"t": track}).scalar()
    assert count == 3


def test_cue_client_id_is_unique_per_track(conn: Connection, owner: uuid.UUID, track: uuid.UUID) -> None:
    make_cue(conn, track, owner, "same")
    _fails(conn, lambda: make_cue(conn, track, owner, "same"))
    other = make_track(conn, make_project(conn, owner), owner)
    make_cue(conn, other, owner, "same")  # fine in another track


def test_child_rows_cannot_claim_another_owner(conn: Connection, owner: uuid.UUID, track: uuid.UUID) -> None:
    intruder = create_user(conn)
    project = make_project(conn, owner)
    _fails(conn, lambda: make_track(conn, project, intruder))
    _fails(conn, lambda: make_cue(conn, track, intruder, "x"))


def test_one_primary_track_per_project(conn: Connection, owner: uuid.UUID) -> None:
    project = make_project(conn, owner)
    make_track(conn, project, owner, primary=True)
    make_track(conn, project, owner, primary=False)
    _fails(conn, lambda: make_track(conn, project, owner, primary=True))


@pytest.mark.parametrize("title", ["", "   ", "가" * 61])
def test_project_title_rules(conn: Connection, owner: uuid.UUID, title: str) -> None:
    _fails(conn, lambda: make_project(conn, owner, title))


def test_project_local_id_prevents_duplicate_migration(conn: Connection, owner: uuid.UUID) -> None:
    q = text("insert into public.projects (owner_id, title, local_id) values (:o, 't', 'local-1')")
    conn.execute(q, {"o": owner})
    _fails(conn, lambda: conn.execute(q, {"o": owner}))


def _job(conn: Connection, owner: uuid.UUID, project: uuid.UUID, **values: object) -> uuid.UUID:
    params = {"features": ["transcription"], "status": "queued", "error_code": None, **values}
    return conn.execute(
        text(
            "insert into public.ai_jobs (owner_id, project_id, features, status, error_code) "
            "values (:o, :p, :features, :status, :error_code) returning id"
        ),
        {"o": owner, "p": project, **params},
    ).scalar_one()


def test_ai_job_rules(conn: Connection, owner: uuid.UUID) -> None:
    project = make_project(conn, owner)
    _fails(conn, lambda: _job(conn, owner, project, features=[]))
    _fails(conn, lambda: _job(conn, owner, project, features=["telepathy"]))
    _fails(conn, lambda: _job(conn, owner, project, status="done"))
    _fails(conn, lambda: _job(conn, owner, project, status="failed"))  # failed needs an error code
    _job(conn, owner, project, status="failed", error_code="internal")


def test_only_one_active_job_per_project(conn: Connection, owner: uuid.UUID) -> None:
    project = make_project(conn, owner)
    _job(conn, owner, project, status="processing")
    _fails(conn, lambda: _job(conn, owner, project, status="queued"))
    _job(conn, owner, project, status="needs-review")  # finished jobs don't block


def test_usage_cannot_be_reserved_twice_for_a_job(conn: Connection, owner: uuid.UUID) -> None:
    job = _job(conn, owner, make_project(conn, owner))
    q = text(
        "insert into public.usage_records (owner_id, job_id, feature, quantity_seconds, period_month) "
        "values (:o, :j, 'transcription', 60, date '2026-11-01')"
    )
    conn.execute(q, {"o": owner, "j": job})
    _fails(conn, lambda: conn.execute(q, {"o": owner, "j": job}))


def test_usage_period_must_be_month_start(conn: Connection, owner: uuid.UUID) -> None:
    q = text(
        "insert into public.usage_records (owner_id, feature, quantity_seconds, period_month) "
        "values (:o, 'transcription', 60, date '2026-11-15')"
    )
    _fails(conn, lambda: conn.execute(q, {"o": owner}))


def test_consent_records_are_immutable(conn: Connection, owner: uuid.UUID) -> None:
    conn.execute(
        text(
            "insert into public.consent_records (user_id, consent_type, document_version, granted) "
            "values (:u, 'terms', '2026-11-01', true)"
        ),
        {"u": owner},
    )
    upd = text("update public.consent_records set granted = false where user_id = :u")
    _fails(conn, lambda: conn.execute(upd, {"u": owner}), DBAPIError)


def test_media_rules(conn: Connection, owner: uuid.UUID) -> None:
    def media(**values: object) -> None:
        params = {"status": "uploaded", "deleted_at": None, "size": 100, "sha": None, **values}
        conn.execute(
            text(
                "insert into public.media_assets (owner_id, kind, status, storage_bucket, storage_path, mime_type, "
                "size_bytes, sha256, deleted_at) values (:o, 'audio', :status, 'ai-audio', :path, 'audio/webm', "
                ":size, :sha, :deleted_at)"
            ),
            {"o": owner, "path": f"{owner}/{uuid.uuid4()}.webm", **params},
        )

    _fails(conn, lambda: media(size=0))
    _fails(conn, lambda: media(status="deleted"))  # deleted needs deleted_at
    _fails(conn, lambda: media(sha="not-a-hash"))
    media()
    expires = conn.execute(
        text("select expires_at - created_at from public.media_assets where owner_id = :o"), {"o": owner}
    ).scalar_one()
    assert expires.days == 7


def test_one_current_subscription_per_user(conn: Connection, owner: uuid.UUID) -> None:
    q = text("insert into public.subscriptions (user_id, plan_id, status) values (:u, :p, :s)")
    conn.execute(q, {"u": owner, "p": "starter", "s": "active"})
    _fails(conn, lambda: conn.execute(q, {"u": owner, "p": "team", "s": "trialing"}))
    conn.execute(q, {"u": owner, "p": "team", "s": "canceled"})
    _fails(conn, lambda: conn.execute(q, {"u": owner, "p": "enterprise", "s": "canceled"}))


def test_updated_at_trigger(conn: Connection, owner: uuid.UUID) -> None:
    project = make_project(conn, owner)
    conn.execute(text("update public.projects set updated_at = now() - interval '1 day' where id = :p"), {"p": project})
    row = conn.execute(
        text("select updated_at >= now() - interval '1 minute' from public.projects where id = :p"), {"p": project}
    )
    assert row.scalar() is True
