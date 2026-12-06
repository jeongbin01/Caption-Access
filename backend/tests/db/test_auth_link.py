"""users <-> profiles: account deletion cascades to every piece of user data."""

from sqlalchemy import Connection, text

from tests.db.conftest import create_user, make_cue, make_project, make_track


def test_deleting_user_removes_all_their_data(conn: Connection) -> None:
    uid = create_user(conn)
    project = make_project(conn, uid)
    make_cue(conn, make_track(conn, project, uid), uid)
    conn.execute(text("insert into public.user_preferences (user_id) values (:u)"), {"u": uid})
    conn.execute(
        text(
            "insert into public.auth_sessions (user_id, family_id, token_hash, expires_at) "
            "values (:u, gen_random_uuid(), repeat('a', 64), now() + interval '1 day')"
        ),
        {"u": uid},
    )
    conn.execute(text("delete from public.users where id = :u"), {"u": uid})
    for table, col in [("profiles", "id"), ("projects", "owner_id"), ("caption_cues", "owner_id"),
                       ("user_preferences", "user_id"), ("auth_sessions", "user_id")]:  # fmt: skip
        count = conn.execute(text(f"select count(*) from public.{table} where {col} = :u"), {"u": uid})  # noqa: S608
        assert count.scalar() == 0, table


def test_profile_requires_user(conn: Connection) -> None:
    import uuid

    import pytest
    from sqlalchemy.exc import IntegrityError

    with pytest.raises(IntegrityError):
        conn.execute(text("insert into public.profiles (id, display_name) values (:u, 'x')"), {"u": uuid.uuid4()})


def test_emails_are_unique_and_normalized(conn: Connection) -> None:
    import pytest
    from sqlalchemy.exc import IntegrityError

    create_user(conn, email="dup@example.com")
    with pytest.raises(IntegrityError), conn.begin_nested():
        create_user(conn, email="dup@example.com")
    with pytest.raises(IntegrityError), conn.begin_nested():
        create_user(conn, email="Upper@Example.com")


def test_deleting_project_keeps_media_row_for_purge(conn: Connection) -> None:
    uid = create_user(conn)
    project = make_project(conn, uid)
    conn.execute(
        text(
            "insert into public.media_assets (owner_id, project_id, kind, storage_bucket, storage_path, mime_type, "
            "size_bytes) values (:u, :p, 'audio', 'ai-audio', :path, 'audio/webm', 10)"
        ),
        {"u": uid, "p": project, "path": f"{uid}/a.webm"},
    )
    conn.execute(text("delete from public.projects where id = :p"), {"p": project})
    row = conn.execute(text("select owner_id, project_id from public.media_assets where owner_id = :u"), {"u": uid})
    owner_id, project_id = row.one()
    assert owner_id == uid and project_id is None
