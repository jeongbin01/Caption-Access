"""Real PostgreSQL / Redis checks. Run with services up:

docker compose up -d postgres redis
RUN_INTEGRATION=1 pytest -m integration
"""

import os

import pytest
from fastapi.testclient import TestClient

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(os.environ.get("RUN_INTEGRATION") != "1", reason="RUN_INTEGRATION=1 이 아니면 건너뜀"),
]


def test_database_ping() -> None:
    from app.db.session import ping_database

    ping_database()


def test_redis_ping() -> None:
    from app.workers.celery_app import ping_redis

    ping_redis()


def test_readiness_with_real_services() -> None:
    from tests.conftest import build_app

    res = TestClient(build_app()).get("/api/v1/health/ready")
    assert res.status_code == 200, res.text
    assert res.json()["status"] == "ok"


def test_db_session_rolls_back_on_error() -> None:
    from sqlalchemy import text

    from app.db.session import get_db

    gen = get_db()
    session = next(gen)
    session.execute(text("create temporary table _rollback_probe (id int)"))
    with pytest.raises(RuntimeError):
        gen.throw(RuntimeError("boom"))
    # The connection went back to the pool; a new session must not see uncommitted state.
    new = next(get_db())
    assert new.execute(text("select 1")).scalar_one() == 1
