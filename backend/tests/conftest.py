import os
from collections.abc import Iterator

# Test settings must be in place before `app` modules read them.
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("CORS_ORIGINS", "http://localhost:3000")
os.environ.setdefault("LOG_LEVEL", "WARNING")
# Unit tests must never reach a real service or read deployment secrets, even when run inside the
# dev container (whose env points at the dev database). Integration runs (RUN_INTEGRATION=1) supply
# their own DATABASE_URL, which must be a separate test database.
for _name in (
    "JWT_SECRET_KEY",
    "MAIL_OUTBOX_DIR",
    "SMTP_HOST",
    "SMTP_USER",
    "SMTP_PASSWORD",
    "APP_BASE_URL",
    "RATE_LIMIT_ENABLED",
    "SMTP_PORT",
    "SMTP_STARTTLS",
    "SMTP_FROM_EMAIL",
    "MAIL_VIA_WORKER",
    "MAIL_PROVIDER",
    "SMTP_SSL",
    "SMTP_FROM_NAME",
    "SMTP_REPLY_TO",
    "AUTH_EMAIL_PROVIDER",  # tests must never call the real Supabase project
    "SUPABASE_URL",
    "SUPABASE_PUBLISHABLE_KEY",  # the dev compose turns limits off; tests check the real defaults
    "AI_PROVIDER",  # the dev compose enables whisper; unit tests use the "none" default or a fake
    "WHISPER_CPU_THREADS",
    "DIARIZATION_PROVIDER",
    "DIARIZATION_EMBEDDING",
    "SOUND_PROVIDER",
):
    os.environ.pop(_name, None)
if os.environ.get("RUN_INTEGRATION") != "1":
    os.environ["DATABASE_URL"] = "postgresql+psycopg://unit-test@127.0.0.1:1/unit_test"
    os.environ["REDIS_URL"] = "redis://127.0.0.1:1/0"

import pytest  # noqa: E402
from fastapi import APIRouter, FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from app.core.config import Settings  # noqa: E402
from app.core.errors import NotFoundError  # noqa: E402
from app.main import create_app  # noqa: E402


class EchoBody(BaseModel):
    title: str = Field(min_length=1, max_length=5)


def _probe_router() -> APIRouter:
    """Test-only routes that exercise the error handlers."""
    router = APIRouter(prefix="/__test__")

    @router.post("/echo")
    def echo(body: EchoBody) -> EchoBody:
        return body

    @router.get("/missing")
    def missing() -> None:
        raise NotFoundError("프로젝트를 찾을 수 없어요.")

    @router.get("/boom")
    def boom() -> None:
        raise RuntimeError("secret internal detail user@example.com")

    return router


def build_app(**overrides: object) -> FastAPI:
    settings = Settings(**{"app_env": "test", "cors_origins": ["http://localhost:3000"], **overrides})
    app = create_app(settings)
    app.include_router(_probe_router())
    return app


@pytest.fixture
def app() -> FastAPI:
    return build_app()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    # Context manager = one event loop per test instead of one per request (fewer sockets on Windows).
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client
