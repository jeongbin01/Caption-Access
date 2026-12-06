"""Migration 0001 against existing databases: never destroys data, refuses unsafe states.

Each test creates a throwaway database (with the Supabase stand-in) and drops it afterwards.
"""

import uuid
from collections.abc import Iterator

import pytest
from sqlalchemy import Engine, create_engine, make_url, text

from tests.db.conftest import STUB_SQL, run_alembic

# Creates and drops throwaway databases: opt-in only.
pytestmark = pytest.mark.skipif(
    __import__("os").environ.get("RUN_SCRATCH_DB") != "1", reason="RUN_SCRATCH_DB=1 이 아니면 건너뜀 (DB 생성/삭제)"
)


@pytest.fixture
def scratch(db_url: str) -> Iterator[tuple[str, Engine]]:
    name = f"ca_migtest_{uuid.uuid4().hex[:8]}"
    admin = create_engine(db_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f'create database "{name}"'))
    url = make_url(db_url).set(database=name).render_as_string(hide_password=False)
    eng = create_engine(url)
    try:
        yield url, eng
    finally:
        eng.dispose()
        with admin.connect() as c:
            c.execute(text(f'drop database if exists "{name}" with (force)'))
        admin.dispose()


def _apply_stub(eng: Engine) -> None:
    with eng.begin() as c:
        c.exec_driver_sql(STUB_SQL.read_text(encoding="utf-8"))


def _tables(eng: Engine) -> set[str]:
    with eng.connect() as c:
        return set(c.execute(text("select tablename from pg_tables where schemaname = 'public'")).scalars())


def test_refuses_without_supabase_auth(scratch: tuple[str, Engine]) -> None:
    url, eng = scratch
    with pytest.raises(RuntimeError, match="auth.users"):
        run_alembic(url)
    assert "projects" not in _tables(eng)


def test_rerun_on_existing_schema_keeps_data(scratch: tuple[str, Engine]) -> None:
    url, eng = scratch
    _apply_stub(eng)
    run_alembic(url)
    with eng.begin() as c:
        uid = c.execute(text("insert into auth.users (email) values ('a@example.com') returning id")).scalar_one()
        c.execute(text("update public.profiles set display_name = '내가 바꾼 이름' where id = :u"), {"u": uid})
        c.execute(text("insert into public.projects (owner_id, title) values (:u, '보존')"), {"u": uid})
    # Forget the revision and apply 0001 again on top of the existing tables.
    run_alembic(url, "stamp", "base")
    run_alembic(url)
    with eng.connect() as c:
        assert c.execute(text("select display_name from public.profiles")).scalar_one() == "내가 바꾼 이름"
        assert c.execute(text("select title from public.projects")).scalar_one() == "보존"
        policies = c.execute(text("select count(*) from pg_policies where tablename = 'projects'")).scalar_one()
        assert policies == 4  # recreated, not duplicated


def test_incompatible_existing_table_stops_migration(scratch: tuple[str, Engine]) -> None:
    url, eng = scratch
    _apply_stub(eng)
    with eng.begin() as c:
        c.execute(text("create table public.projects (id uuid primary key, user_id uuid, name text)"))
        c.execute(text("insert into public.projects values (gen_random_uuid(), gen_random_uuid(), '기존 데이터')"))
    with pytest.raises(RuntimeError, match=r"public\.projects") as info:
        run_alembic(url)
    assert "owner_id" in str(info.value)
    # Transactional DDL: nothing half-created, existing table and data untouched.
    assert _tables(eng) == {"projects"}
    with eng.connect() as c:
        assert c.execute(text("select name from public.projects")).scalar_one() == "기존 데이터"


def test_foreign_permissive_policy_stops_migration(scratch: tuple[str, Engine], monkeypatch) -> None:  # noqa: ANN001
    url, eng = scratch
    _apply_stub(eng)
    run_alembic(url)
    with eng.begin() as c:
        c.execute(text('create policy "public read" on public.projects for select to authenticated using (true)'))
    run_alembic(url, "stamp", "base")
    with pytest.raises(RuntimeError, match="public read"):
        run_alembic(url)
    monkeypatch.setenv("CA_ALLOW_FOREIGN_POLICIES", "1")
    run_alembic(url)


def test_downgrade_requires_explicit_opt_in(scratch: tuple[str, Engine], monkeypatch) -> None:  # noqa: ANN001
    url, eng = scratch
    _apply_stub(eng)
    run_alembic(url)
    with pytest.raises(RuntimeError, match="CA_ALLOW_DESTRUCTIVE_DOWNGRADE"):
        run_alembic(url, "downgrade", "base")
    assert "projects" in _tables(eng)
    monkeypatch.setenv("CA_ALLOW_DESTRUCTIVE_DOWNGRADE", "1")
    run_alembic(url, "downgrade", "base")
    assert _tables(eng) == {"alembic_version"}
