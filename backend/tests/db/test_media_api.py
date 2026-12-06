"""Media API against the real database with local storage in a temp directory."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text

from app.api.v1.media import get_storage
from app.services import media as media_service
from app.storage import LocalStorage
from tests.db.conftest import auth

MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + bytes(range(256)) * 8
HTML = b"<!doctype html><script>alert(1)</script>" + b" " * 100


@pytest.fixture
def storage(app: FastAPI, tmp_path: Path) -> LocalStorage:
    s = LocalStorage(str(tmp_path / "storage"))
    app.dependency_overrides[get_storage] = lambda: s
    return s


@pytest.fixture
def owner(api: TestClient, make_user) -> Iterator[dict]:  # noqa: ANN001
    uid, email = make_user("업로더")
    headers = auth(uid, email)
    pid = api.post("/api/v1/projects", json={"title": "미디어 프로젝트"}, headers=headers).json()["id"]
    yield {"headers": headers, "project": pid, "uid": uid}


def _consent(api: TestClient, headers: dict, kind: str = "ai_audio_upload", granted: bool = True) -> None:
    res = api.post(
        "/api/v1/me/consents",
        json={"consent_type": kind, "granted": granted, "document_version": "2026-11-01"},
        headers=headers,
    )
    assert res.status_code == 201, res.text


def _upload(api: TestClient, owner: dict, body: bytes = MP3, name: str = "녹음.mp3", mime: str = "audio/mpeg",
            kind: str = "audio"):  # fmt: skip
    return api.post(
        f"/api/v1/projects/{owner['project']}/media",
        params={"kind": kind, "filename": name},
        content=body,
        headers={**owner["headers"], "Content-Type": mime},
    )


def test_upload_requires_consent(api: TestClient, owner: dict, storage: LocalStorage) -> None:
    res = _upload(api, owner)
    assert res.status_code == 403 and res.json()["error"]["code"] == "consent_required"
    _consent(api, owner["headers"], granted=False)
    assert _upload(api, owner).status_code == 403


def test_upload_requires_current_consent_version(
    api: TestClient, owner: dict, storage: LocalStorage, engine: Engine
) -> None:
    # An older notice version no longer counts; the API refuses to record a new grant for it.
    stale = api.post(
        "/api/v1/me/consents",
        json={"consent_type": "ai_audio_upload", "granted": True, "document_version": "1999-01-01"},
        headers=owner["headers"],
    )
    assert stale.status_code == 409
    with engine.begin() as c:
        c.execute(
            text(
                "insert into public.consent_records (user_id, consent_type, document_version, granted) "
                "values (:u, 'ai_audio_upload', '1999-01-01', true)"
            ),
            {"u": owner["uid"]},
        )
    res = _upload(api, owner)
    assert res.status_code == 403 and res.json()["error"]["code"] == "consent_outdated"
    _consent(api, owner["headers"])
    assert _upload(api, owner).status_code == 201


def test_upload_download_delete(api: TestClient, owner: dict, storage: LocalStorage, engine: Engine) -> None:
    _consent(api, owner["headers"])
    res = _upload(api, owner)
    assert res.status_code == 201, res.text
    media = res.json()
    assert media["status"] == "verified" and media["size_bytes"] == len(MP3)
    assert media["original_filename"] == "녹음.mp3" and len(media["sha256"]) == 64

    # Stored under a server-generated key, not the user's file name.
    with engine.connect() as c:
        key = c.execute(text("select storage_path from public.media_assets where id = :i"), {"i": media["id"]}).scalar()
    assert key == f"{owner['uid']}/{media['id']}.mp3"
    assert storage.local_path(key).read_bytes() == MP3  # type: ignore[union-attr]

    listed = api.get(f"/api/v1/projects/{owner['project']}/media", headers=owner["headers"]).json()["items"]
    assert [m["id"] for m in listed] == [media["id"]]

    link = api.get(f"/api/v1/media/{media['id']}/download-url", headers=owner["headers"]).json()
    assert link["expires_in"] == 300
    parts = urlsplit(link["url"])
    file_res = api.get(f"{parts.path}?{parts.query}")  # no cookie / token needed: the link is the capability
    assert file_res.status_code == 200 and file_res.content == MP3
    assert file_res.headers["content-type"] == "audio/mpeg"
    assert file_res.headers["x-content-type-options"] == "nosniff"
    ranged = api.get(f"{parts.path}?{parts.query}", headers={"Range": "bytes=0-9"})
    assert ranged.status_code == 206 and ranged.content == MP3[:10]

    tampered = parts.query.replace("signature=", "signature=x")
    assert api.get(f"{parts.path}?{tampered}").status_code in (403, 422)

    assert api.delete(f"/api/v1/media/{media['id']}", headers=owner["headers"]).status_code == 204
    assert not storage.exists(key)
    assert api.get(f"/api/v1/media/{media['id']}", headers=owner["headers"]).status_code == 404
    assert api.get(f"{parts.path}?{parts.query}").status_code == 404


def test_rejects_disguised_and_oversized_files(
    api: TestClient, owner: dict, storage: LocalStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    _consent(api, owner["headers"])
    res = _upload(api, owner, body=HTML)
    assert res.status_code == 415
    res = _upload(api, owner, name="evil.html", mime="text/html")
    assert res.status_code == 415
    assert _upload(api, owner, body=b"").status_code == 422

    settings = api.app.state.settings  # type: ignore[attr-defined]
    monkeypatch.setattr(settings, "max_upload_mb", 1)
    big = MP3 + b"\x00" * (1024 * 1024)
    res = _upload(api, owner, body=big)
    assert res.status_code == 413
    # Nothing half-written is left behind.
    assert not any(p.is_file() for p in storage.root.rglob("*") if ".tmp" not in p.parts)


def test_other_users_cannot_touch_media(api: TestClient, owner: dict, storage: LocalStorage, make_user) -> None:  # noqa: ANN001
    _consent(api, owner["headers"])
    media_id = _upload(api, owner).json()["id"]
    uid, email = make_user("남")
    other = auth(uid, email)
    assert api.get(f"/api/v1/media/{media_id}", headers=other).status_code == 404
    assert api.get(f"/api/v1/media/{media_id}/download-url", headers=other).status_code == 404
    assert api.delete(f"/api/v1/media/{media_id}", headers=other).status_code == 404
    assert api.get(f"/api/v1/projects/{owner['project']}/media", headers=other).json()["items"] == []
    # Uploading into someone else's project fails too.
    _consent(api, other)
    res = _upload(api, {"project": owner["project"], "headers": other})
    assert res.status_code == 404
    assert api.get(f"/api/v1/media/{media_id}").status_code == 401  # anonymous


def test_account_deletion_removes_files(api: TestClient, mailer, storage: LocalStorage, engine: Engine) -> None:  # noqa: ANN001
    from app.core.security import hash_password
    from tests.db.conftest import PASSWORD

    email = "media-owner-" + datetime.now(UTC).strftime("%H%M%S%f") + "@example.com"
    with engine.begin() as c:
        uid = c.execute(
            text(
                "insert into public.users (email, password_hash, email_verified_at) values (:e, :h, now()) returning id"
            ),
            {"e": email, "h": hash_password(PASSWORD)},
        ).scalar_one()
        c.execute(text("insert into public.profiles (id, display_name) values (:u, 'x')"), {"u": uid})
    headers = auth(uid, email)
    pid = api.post("/api/v1/projects", json={"title": "p"}, headers=headers).json()["id"]
    owner = {"headers": headers, "project": pid, "uid": uid}
    _consent(api, headers)
    media_id = _upload(api, owner).json()["id"]
    key = f"{uid}/{media_id}.mp3"
    assert storage.exists(key)
    res = api.request("DELETE", "/api/v1/me", json={"confirm_email": email, "password": PASSWORD}, headers=headers)
    assert res.status_code == 204
    assert not storage.exists(key)


def test_purge_expired(api: TestClient, owner: dict, storage: LocalStorage, engine: Engine) -> None:
    _consent(api, owner["headers"])
    media_id = _upload(api, owner).json()["id"]
    key = f"{owner['uid']}/{media_id}.mp3"
    from sqlalchemy.orm import Session

    with Session(engine) as db:
        assert media_service.purge_expired(db, storage, now=datetime.now(UTC)).purged == 0
        assert media_service.purge_expired(db, storage, now=datetime.now(UTC) + timedelta(days=8)).purged >= 1
        db.commit()
    assert not storage.exists(key)
    with engine.connect() as c:
        status = c.execute(text("select status from public.media_assets where id = :i"), {"i": media_id}).scalar()
    assert status == "deleted"
