"""The migrated schema: tables, RLS on, privileges, and models matching the database."""

from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from sqlalchemy import Connection, text

from app.models import Base

TABLES = {
    "profiles", "projects", "caption_tracks", "caption_cues", "media_assets", "ai_jobs",
    "user_preferences", "caption_styles", "ui_themes", "ai_job_results", "usage_records",
    "subscriptions", "consent_records", "users",
}  # fmt: skip
AUTH_ONLY = {"auth_sessions", "auth_tokens"}  # API-only: RLS on, no policies, no grants

SERVER_WRITTEN = {"media_assets", "ai_jobs", "ai_job_results", "usage_records", "subscriptions"}


def test_all_tables_exist_with_rls(conn: Connection) -> None:
    rows = conn.execute(
        text("select tablename, rowsecurity from pg_tables where schemaname = 'public' and tablename = any(:t)"),
        {"t": list(TABLES)},
    ).all()
    assert {r.tablename for r in rows} == TABLES
    assert all(r.rowsecurity for r in rows)


def test_every_table_has_own_row_policies(conn: Connection) -> None:
    rows = conn.execute(
        text("select tablename, policyname, roles::text as roles from pg_policies where schemaname = 'public'")
    ).all()
    by_table: dict[str, set[str]] = {}
    for r in rows:
        assert r.policyname.startswith("ca_")
        assert r.roles == "{authenticated}"
        by_table.setdefault(r.tablename, set()).add(r.policyname)
    assert set(by_table) == TABLES


def test_anon_has_no_table_privileges(conn: Connection) -> None:
    for table in [*TABLES, "alembic_version"]:
        for priv in ("select", "insert", "update", "delete"):
            allowed = conn.execute(
                text("select has_table_privilege('anon', :t, :p)"), {"t": f"public.{table}", "p": priv}
            )
            assert allowed.scalar() is False, f"anon {priv} {table}"


def test_server_written_tables_are_read_only_for_users(conn: Connection) -> None:
    for table in SERVER_WRITTEN:
        q = text("select has_table_privilege('authenticated', :t, :p)")
        assert conn.execute(q, {"t": f"public.{table}", "p": "select"}).scalar() is True
        for priv in ("insert", "update", "delete"):
            assert conn.execute(q, {"t": f"public.{table}", "p": priv}).scalar() is False, f"{priv} {table}"


def test_alembic_version_is_hidden_from_users(conn: Connection) -> None:
    q = text("select has_table_privilege('authenticated', 'public.alembic_version', 'select')")
    assert conn.execute(q).scalar() is False


def test_models_match_migrated_database(conn: Connection) -> None:
    def include(obj, name, type_, reflected, compare_to):  # noqa: ANN001
        if type_ == "table":
            return getattr(obj, "schema", None) in (None, "public") and name != "alembic_version"
        return True

    ctx = MigrationContext.configure(conn, opts={"include_object": include, "compare_type": True})
    diff = compare_metadata(ctx, Base.metadata)
    assert diff == [], diff


def test_auth_tables_are_closed_to_user_roles(conn: Connection) -> None:
    for table in AUTH_ONLY:
        assert conn.execute(text("select relrowsecurity from pg_class where oid = cast(:t as regclass)"),
                            {"t": f"public.{table}"}).scalar() is True  # fmt: skip
        for role in ("anon", "authenticated"):
            for priv in ("select", "insert", "update", "delete"):
                q = text("select has_table_privilege(:r, :t, :p)")
                assert conn.execute(q, {"r": role, "t": f"public.{table}", "p": priv}).scalar() is False


def test_password_hash_is_not_readable_by_users(conn: Connection) -> None:
    q = text("select has_column_privilege('authenticated', 'public.users', :c, 'select')")
    assert conn.execute(q, {"c": "email"}).scalar() is True
    assert conn.execute(q, {"c": "password_hash"}).scalar() is False
    for priv in ("insert", "update", "delete"):
        assert (
            conn.execute(text("select has_table_privilege('authenticated', 'public.users', :p)"), {"p": priv}).scalar()
            is False
        )


def test_no_policy_uses_supabase_auth_uid(conn: Connection) -> None:
    rows = conn.execute(
        text("select policyname from pg_policies where schemaname = 'public' "
             "and (coalesce(qual, '') like '%auth.uid%' or coalesce(with_check, '') like '%auth.uid%')")
    ).all()  # fmt: skip
    assert rows == []
