"""/api/v1/me against the real database, and the user-scoped (RLS) session."""

import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.api.deps import _apply_user_role
from app.core.config import Settings
from app.core.security import AuthUser
from app.db.session import get_session_factory
from tests.db.conftest import auth


def test_me_returns_profile_and_pending_consents(api: TestClient, make_user) -> None:  # noqa: ANN001
    uid, email = make_user("지훈")
    body = api.get("/api/v1/me", headers=auth(uid, email)).json()
    assert body["id"] == str(uid)
    assert body["email"] == email
    assert body["display_name"] == "지훈"
    assert body["locale"] == "ko"
    assert body["pending_consents"] == ["terms", "privacy"]


def test_signup_consents_count_as_agreed(api: TestClient, make_user) -> None:  # noqa: ANN001
    s = Settings()
    uid, email = make_user(consents={"terms": s.terms_version, "privacy": s.privacy_version})
    body = api.get("/api/v1/me", headers=auth(uid, email)).json()
    assert body["pending_consents"] == []
    assert body["consents"]["terms"]["document_version"] == s.terms_version
    records = api.get("/api/v1/me/consents", headers=auth(uid, email)).json()
    assert {r["consent_type"] for r in records} == {"terms", "privacy"}


def test_outdated_signup_consent_stays_pending(api: TestClient, make_user) -> None:  # noqa: ANN001
    uid, email = make_user(consents={"terms": "2020-01-01", "privacy": Settings().privacy_version})
    assert api.get("/api/v1/me", headers=auth(uid, email)).json()["pending_consents"] == ["terms"]


def test_update_profile(api: TestClient, make_user) -> None:  # noqa: ANN001
    uid, email = make_user()
    res = api.patch("/api/v1/me", headers=auth(uid, email), json={"display_name": "  새 이름 ", "locale": "en"})
    assert res.status_code == 200
    assert res.json()["display_name"] == "새 이름"
    assert res.json()["locale"] == "en"


@pytest.mark.parametrize("body", [{"display_name": ""}, {"display_name": "가" * 31}, {"locale": "korean"}])
def test_update_profile_validation(api: TestClient, make_user, body: dict) -> None:  # noqa: ANN001
    uid, email = make_user()
    assert api.patch("/api/v1/me", headers=auth(uid, email), json=body).status_code == 422


def test_users_only_change_their_own_profile(api: TestClient, make_user, engine: Engine) -> None:  # noqa: ANN001
    a, a_email = make_user("A")
    b, b_email = make_user("B")
    api.patch("/api/v1/me", headers=auth(b, b_email), json={"display_name": "B2"})
    with engine.connect() as c:
        names = dict(
            c.execute(text("select id, display_name from public.profiles where id = any(:i)"), {"i": [a, b]}).all()
        )
    assert names == {a: "A", b: "B2"}


def test_record_consent_and_version_check(api: TestClient, make_user) -> None:  # noqa: ANN001
    uid, email = make_user()
    version = Settings().terms_version
    ok = api.post("/api/v1/me/consents", headers=auth(uid, email), json={"consent_type": "terms", "granted": True,
                                                                         "document_version": version})  # fmt: skip
    assert ok.status_code == 201
    assert ok.json()["consent_type"] == "terms"
    old = api.post("/api/v1/me/consents", headers=auth(uid, email), json={"consent_type": "terms", "granted": True,
                                                                          "document_version": "1999-01-01"})  # fmt: skip
    assert old.status_code == 409
    ai = api.post("/api/v1/me/consents", headers=auth(uid, email), json={"consent_type": "ai_audio_upload",
                                                                         "granted": False, "document_version": "v1"})  # fmt: skip
    assert ai.status_code == 201
    assert api.get("/api/v1/me", headers=auth(uid, email)).json()["pending_consents"] == ["privacy"]


def test_token_for_deleted_user_is_401(api: TestClient) -> None:
    uid = uuid.uuid4()  # validly signed token, but no such account (and so no live session)
    res = api.get("/api/v1/me", headers=auth(uid, "ghost@example.com"))
    assert res.status_code == 401
    assert res.json()["error"]["code"] == "session_revoked"


def test_user_session_runs_as_authenticated_in_every_transaction(make_user) -> None:  # noqa: ANN001
    uid, email = make_user()
    user = AuthUser(id=uid, session_id=uuid.uuid4())
    session = get_session_factory()()
    _apply_user_role(session, user)
    try:
        for _ in range(2):  # second iteration = new transaction after commit
            row = session.execute(text("select current_user, public.ca_current_user_id()")).one()
            assert row == ("authenticated", uid)
            session.commit()
        # RLS is really on: other users' rows are invisible even without a WHERE clause.
        assert session.execute(text("select count(*) from public.profiles")).scalar_one() == 1
    finally:
        session.close()
