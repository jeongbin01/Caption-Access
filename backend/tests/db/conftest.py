"""Database tests against a real Postgres.

Run them against a SEPARATE test database, never the dev one (the fixtures migrate it to head
and the API tests commit rows):

    DATABASE_URL=postgresql+psycopg://<user>:<password>@127.0.0.1:15432/caption_access_test     RUN_INTEGRATION=1 pytest tests/db

The test database needs the legacy auth bootstrap once (revisions 0001-0002 depend on it):
`psql -d caption_access_test -f db/local-init/00_supabase_stub.sql`.
Tests that create and drop scratch databases also need RUN_SCRATCH_DB=1.
"""

import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Connection, Engine, create_engine, text

from app.api.deps import get_limiter, get_mailer
from app.core.config import get_settings
from app.core.rate_limit import MemoryRateLimiter
from app.core.security import hash_password
from tests.auth_helpers import TEST_JWT_SECRET, claims, sign
from tests.conftest import build_app

BACKEND_DIR = Path(__file__).resolve().parents[2]
STUB_SQL = BACKEND_DIR / "db" / "local-init" / "00_supabase_stub.sql"


def pytest_collection_modifyitems(items: list[pytest.Item]) -> None:
    skip = pytest.mark.skip(reason="RUN_INTEGRATION=1 이 아니면 건너뜀")
    for item in items:
        if "tests/db/" in item.nodeid.replace("\\", "/"):
            item.add_marker(pytest.mark.integration)
            if os.environ.get("RUN_INTEGRATION") != "1":
                item.add_marker(skip)


def run_alembic(url: str, action: str = "upgrade", revision: str = "head") -> None:
    """Runs an Alembic command against `url` (env.py reads DATABASE_URL from settings)."""
    from alembic.config import Config

    from alembic import command

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    previous = os.environ.get("DATABASE_URL")
    os.environ["DATABASE_URL"] = url
    get_settings.cache_clear()
    try:
        getattr(command, action)(cfg, revision)
    finally:
        if previous is None:
            os.environ.pop("DATABASE_URL", None)
        else:
            os.environ["DATABASE_URL"] = previous
        get_settings.cache_clear()


@pytest.fixture(scope="session")
def db_url() -> str:
    return get_settings().database_url.get_secret_value()


@pytest.fixture(scope="session")
def engine(db_url: str) -> Iterator[Engine]:
    run_alembic(db_url)
    eng = create_engine(db_url)
    yield eng
    eng.dispose()


@pytest.fixture
def conn(engine: Engine) -> Iterator[Connection]:
    with engine.connect() as connection:
        tx = connection.begin()
        try:
            yield connection
        finally:
            tx.rollback()


def create_user(conn: Connection, email: str | None = None, name: str = "테스트") -> uuid.UUID:
    """A verified account with a profile (what registration + email verification produce)."""
    uid = conn.execute(
        text("insert into public.users (email, email_verified_at) values (:e, now()) returning id"),
        {"e": email or f"{uuid.uuid4().hex[:8]}@example.com"},
    ).scalar_one()
    conn.execute(text("insert into public.profiles (id, display_name) values (:u, :n)"), {"u": uid, "n": name})
    return uid


def act_as(conn: Connection, user_id: uuid.UUID | None) -> None:
    """Switch the current transaction to what an API request runs as."""
    conn.execute(text("reset role"))
    if user_id is None:
        conn.execute(text("select set_config('ca.user_id', '', true)"))
        conn.execute(text("set local role anon"))
        return
    conn.execute(text("select set_config('ca.user_id', :u, true)"), {"u": str(user_id)})
    conn.execute(text("set local role authenticated"))


def act_as_admin(conn: Connection) -> None:
    conn.execute(text("reset role"))


def make_project(conn: Connection, owner: uuid.UUID, title: str = "프로젝트") -> uuid.UUID:
    return conn.execute(
        text("insert into public.projects (owner_id, title) values (:o, :t) returning id"), {"o": owner, "t": title}
    ).scalar_one()


def make_track(conn: Connection, project: uuid.UUID, owner: uuid.UUID, primary: bool = True) -> uuid.UUID:
    return conn.execute(
        text(
            "insert into public.caption_tracks (project_id, owner_id, language, label, is_primary) "
            "values (:p, :o, 'ko', '한국어', :pr) returning id"
        ),
        {"p": project, "o": owner, "pr": primary},
    ).scalar_one()


def make_cue(conn: Connection, track: uuid.UUID, owner: uuid.UUID, client_id: str = "c1", **values: object) -> None:
    params = {"start_ms": 0, "end_ms": 1000, "kind": "dialogue", "speaker": None, "text": "안녕하세요.", **values}
    conn.execute(
        text(
            "insert into public.caption_cues (track_id, owner_id, client_id, start_ms, end_ms, kind, speaker, text) "
            "values (:t, :o, :c, :start_ms, :end_ms, :kind, :speaker, :text)"
        ),
        {"t": track, "o": owner, "c": client_id, **params},
    )


# --- API against the real database (data is committed; users are deleted afterwards) ---
class CapturingMailer:
    configured = True

    def __init__(self) -> None:
        self.sent: list[tuple[str, str, str]] = []
        self.html: list[str | None] = []

    def send(self, to: str, subject: str, body: str, html: str | None = None) -> None:
        self.sent.append((to, subject, body))
        self.html.append(html)

    def last_token(self, to: str) -> str:
        body = next(b for t, _, b in reversed(self.sent) if t == to and "#token=" in b)
        return body.split("#token=", 1)[1].split()[0]


@pytest.fixture
def mailer() -> CapturingMailer:
    return CapturingMailer()


@pytest.fixture
def app(mailer: CapturingMailer) -> FastAPI:
    app = build_app(jwt_secret_key=TEST_JWT_SECRET)
    # Flows send several emails to one address within seconds; the cooldown has its own test.
    limiter = MemoryRateLimiter(ignore=frozenset({"email:cooldown"}))
    app.dependency_overrides[get_mailer] = lambda: mailer
    app.dependency_overrides[get_limiter] = lambda: limiter
    return app


@pytest.fixture
def api(app: FastAPI, engine: Engine) -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c


PASSWORD = "test-pass-1234"


@pytest.fixture
def make_user(engine: Engine) -> Iterator:
    """Creates a verified user with PASSWORD directly in the database."""
    created: list[uuid.UUID] = []

    def _make(name: str = "테스터", consents: dict | None = None) -> tuple[uuid.UUID, str]:
        email = f"{uuid.uuid4().hex[:10]}@example.com"
        with engine.begin() as c:
            uid = c.execute(
                text(
                    "insert into public.users (email, password_hash, email_verified_at) "
                    "values (:e, :h, now()) returning id"
                ),
                {"e": email, "h": hash_password(PASSWORD)},
            ).scalar_one()
            c.execute(text("insert into public.profiles (id, display_name) values (:u, :n)"), {"u": uid, "n": name})
            for kind, version in (consents or {}).items():
                c.execute(
                    text(
                        "insert into public.consent_records (user_id, consent_type, document_version, granted, context) "
                        'values (:u, :k, :v, true, \'{"source":"signup"}\'::jsonb)'
                    ),
                    {"u": uid, "k": kind, "v": version},
                )
        created.append(uid)
        return uid, email

    yield _make
    with engine.begin() as c:
        c.execute(text("delete from public.users where id = any(:ids)"), {"ids": created})


def login(api: TestClient, email: str, password: str = PASSWORD) -> dict[str, str]:
    """Signs in with cookies; returns headers carrying the CSRF token for writes."""
    res = api.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert res.status_code == 200, res.text
    return {"X-CSRF-Token": res.json()["csrf_token"]}


_auth_engine: Engine | None = None


def auth(uid: uuid.UUID, email: str) -> dict[str, str]:  # noqa: ARG001
    """Bearer header for a fresh server-side session of `uid` (several users per client)."""
    global _auth_engine
    if _auth_engine is None:
        _auth_engine = create_engine(get_settings().database_url.get_secret_value())
    sid = uuid.uuid4()
    with _auth_engine.begin() as c:
        exists = c.execute(text("select 1 from public.users where id = :u"), {"u": uid}).scalar()
        if exists:
            c.execute(
                text(
                    "insert into public.auth_sessions (user_id, family_id, token_hash, expires_at) "
                    "values (:u, :f, :h, now() + interval '1 hour')"
                ),
                {"u": uid, "f": sid, "h": uuid.uuid4().hex * 2},
            )
    return {"Authorization": f"Bearer {sign(claims(uid, sid))}"}
