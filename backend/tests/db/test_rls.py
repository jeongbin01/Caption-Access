"""Row-level security: a user reaches only their own rows (`authenticated` role + ca.user_id)."""

import uuid

import pytest
from sqlalchemy import Connection, text
from sqlalchemy.exc import DBAPIError

from tests.db.conftest import act_as, act_as_admin, create_user, make_cue, make_project, make_track


@pytest.fixture
def world(conn: Connection) -> dict[str, uuid.UUID]:
    """User A with a project, track, cue, job, result, media, usage and consent. User B with nothing."""
    a, b = create_user(conn), create_user(conn)
    project = make_project(conn, a, "A의 프로젝트")
    track = make_track(conn, project, a)
    make_cue(conn, track, a)
    job = conn.execute(
        text(
            "insert into public.ai_jobs (owner_id, project_id, features, status) "
            "values (:a, :p, '{transcription}', 'needs-review') returning id"
        ),
        {"a": a, "p": project},
    ).scalar_one()
    conn.execute(
        text(
            "insert into public.ai_job_results (job_id, owner_id, kind, payload, provider, model) "
            "values (:j, :a, 'cues', '[]', 'test', 'test')"
        ),
        {"j": job, "a": a},
    )
    conn.execute(
        text(
            "insert into public.media_assets (owner_id, project_id, kind, storage_bucket, storage_path, mime_type, "
            "size_bytes) values (:a, :p, 'audio', 'ai-audio', :path, 'audio/webm', 10)"
        ),
        {"a": a, "p": project, "path": f"{a}/x.webm"},
    )
    conn.execute(
        text(
            "insert into public.usage_records (owner_id, job_id, feature, quantity_seconds, period_month) "
            "values (:a, :j, 'transcription', 30, date '2026-11-01')"
        ),
        {"a": a, "j": job},
    )
    conn.execute(
        text(
            "insert into public.consent_records (user_id, consent_type, document_version, granted) "
            "values (:a, 'ai_audio_upload', 'v1', true)"
        ),
        {"a": a},
    )
    conn.execute(text("insert into public.user_preferences (user_id) values (:a)"), {"a": a})
    conn.execute(
        text("insert into public.caption_styles (owner_id, name, style) values (:a, '내 스타일', '{}')"), {"a": a}
    )
    conn.execute(text("insert into public.ui_themes (owner_id, name, theme) values (:a, '내 테마', '{}')"), {"a": a})
    conn.execute(
        text("insert into public.subscriptions (user_id, plan_id, status) values (:a, 'starter', 'active')"), {"a": a}
    )
    return {"a": a, "b": b, "project": project, "track": track, "job": job}


A_ROWS = {
    "profiles": 1, "projects": 1, "caption_tracks": 1, "caption_cues": 1, "ai_jobs": 1, "ai_job_results": 1,
    "media_assets": 1, "usage_records": 1, "consent_records": 1, "user_preferences": 1, "caption_styles": 1,
    "ui_themes": 1, "subscriptions": 1,
}  # fmt: skip


def _count(conn: Connection, table: str) -> int:
    return conn.execute(text(f"select count(*) from public.{table}")).scalar_one()  # noqa: S608


def _denied(conn: Connection, sql: str, params: dict) -> None:
    sp = conn.begin_nested()
    with pytest.raises(DBAPIError):
        conn.execute(text(sql), params)
    sp.rollback()


def test_owner_sees_exactly_their_rows(conn: Connection, world: dict) -> None:
    act_as(conn, world["a"])
    assert {t: _count(conn, t) for t in A_ROWS} == A_ROWS


def test_other_user_sees_nothing_of_a(conn: Connection, world: dict) -> None:
    act_as(conn, world["b"])
    counts = {t: _count(conn, t) for t in A_ROWS}
    assert counts == {**{t: 0 for t in A_ROWS}, "profiles": 1}  # only B's own profile


def test_other_user_cannot_modify_by_id(conn: Connection, world: dict) -> None:
    act_as(conn, world["b"])
    upd = conn.execute(text("update public.projects set title = 'hacked' where id = :p"), {"p": world["project"]})
    assert upd.rowcount == 0
    dele = conn.execute(text("delete from public.caption_cues where track_id = :t"), {"t": world["track"]})
    assert dele.rowcount == 0
    act_as_admin(conn)
    title = conn.execute(text("select title from public.projects where id = :p"), {"p": world["project"]})
    assert title.scalar_one() == "A의 프로젝트"


def test_other_user_cannot_insert_rows_owned_by_a(conn: Connection, world: dict) -> None:
    act_as(conn, world["b"])
    _denied(conn, "insert into public.projects (owner_id, title) values (:a, '위장')", {"a": world["a"]})
    _denied(
        conn,
        "insert into public.caption_cues (track_id, owner_id, client_id, start_ms, end_ms, kind, text) "
        "values (:t, :a, 'x', 0, 10, 'dialogue', 'x')",
        {"t": world["track"], "a": world["a"]},
    )


def test_cannot_attach_own_rows_to_someone_elses_project(conn: Connection, world: dict) -> None:
    """IDOR via foreign key: B passes RLS (owner_id = B) but the composite FK rejects A's project."""
    act_as(conn, world["b"])
    _denied(
        conn,
        "insert into public.caption_tracks (project_id, owner_id, language, label) values (:p, :b, 'ko', 'x')",
        {"p": world["project"], "b": world["b"]},
    )


def test_cannot_move_a_row_to_another_owner(conn: Connection, world: dict) -> None:
    act_as(conn, world["a"])
    _denied(conn, "update public.projects set owner_id = :b where id = :p", {"b": world["b"], "p": world["project"]})


def test_users_cannot_write_server_owned_tables(conn: Connection, world: dict) -> None:
    act_as(conn, world["a"])
    _denied(conn, "update public.ai_jobs set status = 'completed' where id = :j", {"j": world["job"]})
    _denied(conn, "update public.usage_records set quantity_seconds = 0 where owner_id = :a", {"a": world["a"]})
    _denied(
        conn,
        "insert into public.subscriptions (user_id, plan_id, status) values (:a, 'team', 'active')",
        {"a": world["a"]},
    )
    _denied(conn, "delete from public.media_assets where owner_id = :a", {"a": world["a"]})


def test_profile_only_name_and_locale_are_editable(conn: Connection, world: dict) -> None:
    act_as(conn, world["a"])
    conn.execute(text("update public.profiles set display_name = '새 이름' where id = :a"), {"a": world["a"]})
    _denied(conn, "update public.profiles set created_at = now() where id = :a", {"a": world["a"]})
    _denied(conn, "delete from public.profiles where id = :a", {"a": world["a"]})


def test_consent_is_append_only_for_users(conn: Connection, world: dict) -> None:
    act_as(conn, world["a"])
    conn.execute(
        text(
            "insert into public.consent_records (user_id, consent_type, document_version, granted) "
            "values (:a, 'privacy', 'v1', true)"
        ),
        {"a": world["a"]},
    )
    _denied(conn, "delete from public.consent_records where user_id = :a", {"a": world["a"]})
    _denied(
        conn,
        "insert into public.consent_records (user_id, consent_type, document_version, granted) "
        "values (:b, 'privacy', 'v1', true)",
        {"b": world["b"]},
    )


def test_anonymous_requests_are_denied(conn: Connection, world: dict) -> None:
    act_as(conn, None)
    for table in ("projects", "caption_cues", "profiles", "ai_jobs"):
        _denied(conn, f"select count(*) from public.{table}", {})  # noqa: S608
