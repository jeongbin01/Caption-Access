"""STEP 08: every route that takes an id refuses another user's id (404) and changes nothing.

One owner gets a project, track with a cue, media, an AI job with a result and a queued job,
a saved caption style and a theme. A second signed-in user then calls every id-bearing route
(and the list routes with the owner's ids as filters). The owner's rows are hashed before and
after: the intruder must not see or change a single row.
"""

import hashlib
import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.storage import LocalStorage
from app.workers.ai_tasks import run_job
from tests.db.conftest import auth
from tests.db.test_ai_jobs import (  # noqa: F401 - fixtures
    RecordingQueue,
    ScriptedProvider,
    _create,
    factory,
    owner,
    provider,
    queue,
    storage,
    wav_bytes,
)

OWNED_TABLES = {
    "projects": "owner_id",
    "caption_tracks": "owner_id",
    "caption_cues": "owner_id",
    "media_assets": "owner_id",
    "ai_jobs": "owner_id",
    "ai_job_results": "owner_id",
    "usage_records": "owner_id",
    "caption_styles": "owner_id",
    "ui_themes": "owner_id",
}


def _snapshot(engine: Engine, uid: uuid.UUID) -> dict[str, str]:
    out = {}
    with engine.connect() as c:
        for table, col in OWNED_TABLES.items():
            rows = c.execute(text(f"select to_jsonb(t) from public.{table} t where {col} = :u order by id"), {"u": uid})  # noqa: S608
            out[table] = hashlib.sha256(
                json.dumps([r[0] for r in rows], sort_keys=True, default=str).encode()
            ).hexdigest()
    return out


@pytest.fixture
def victim(
    api: TestClient,
    owner: dict,  # noqa: F811
    provider: ScriptedProvider,  # noqa: F811
    queue: RecordingQueue,  # noqa: F811
    storage: LocalStorage,  # noqa: F811
    factory: sessionmaker[Session],  # noqa: F811
) -> dict:
    h = owner["headers"]
    made = api.post(f"/api/v1/projects/{owner['project']}/tracks", json={"language": "ko", "label": "비밀"}, headers=h)
    assert made.status_code == 201, made.text
    track = made.json()["id"]
    cues = api.get(f"/api/v1/tracks/{track}/cues", headers=h).json()
    saved = api.put(
        f"/api/v1/tracks/{track}/cues",
        json={
            "mode": "replace",
            "base_revision": cues["revision"],
            "cues": [{"id": "c1", "start": 0, "end": 1, "kind": "dialogue", "text": "비밀 자막"}],
        },
        headers=h,
    )
    assert saved.status_code == 200, saved.text
    done = _create(api, owner).json()["id"]
    assert run_job(uuid.UUID(done), factory, storage, provider, get_settings()) == "needs-review"
    queued = _create(api, owner, idempotency_key=str(uuid.uuid4())).json()["id"]
    assert (
        api.put(
            "/api/v1/settings/caption-styles/style-1", json={"name": "내 스타일", "style": {"size": 1}}, headers=h
        ).status_code
        == 200
    )
    assert (
        api.put("/api/v1/settings/themes/theme-1", json={"name": "내 테마", "theme": {"hue": 1}}, headers=h).status_code
        == 200
    )
    return {**owner, "track": track, "done_job": done, "queued_job": queued}


def test_every_id_route_refuses_another_user(
    api: TestClient,
    victim: dict,
    make_user,  # noqa: ANN001
    engine: Engine,
    wav_bytes: bytes,  # noqa: F811
) -> None:
    before = _snapshot(engine, victim["uid"])
    assert all(before.values())
    other_uid, other_email = make_user("침입자")
    h = auth(other_uid, other_email)
    p, t, m = victim["project"], victim["track"], victim["media"]
    done, queued = victim["done_job"], victim["queued_job"]
    own_project = api.post("/api/v1/projects", json={"title": "내 것"}, headers=h).json()["id"]

    calls = [
        ("GET", f"/api/v1/projects/{p}", None),
        ("PATCH", f"/api/v1/projects/{p}", {"base_revision": 1, "title": "탈취"}),
        ("DELETE", f"/api/v1/projects/{p}", None),
        ("GET", f"/api/v1/projects/{p}/tracks", None),
        ("POST", f"/api/v1/projects/{p}/tracks", {"language": "en", "label": "탈취"}),
        ("GET", f"/api/v1/tracks/{t}/cues", None),
        ("PUT", f"/api/v1/tracks/{t}/cues", {"mode": "replace", "base_revision": 1, "cues": []}),
        ("GET", f"/api/v1/media/{m}", None),
        ("GET", f"/api/v1/media/{m}/download-url", None),
        ("DELETE", f"/api/v1/media/{m}", None),
        (
            "POST",
            f"/api/v1/projects/{p}/ai/jobs",
            {"media_id": m, "features": ["transcription"], "source_language": "ko"},
        ),
        (
            "POST",
            f"/api/v1/projects/{own_project}/ai/jobs",
            {"media_id": m, "features": ["transcription"], "source_language": "ko"},
        ),
        ("GET", f"/api/v1/ai/jobs/{done}", None),
        ("GET", f"/api/v1/ai/jobs/{done}/result", None),
        ("POST", f"/api/v1/ai/jobs/{done}/result/decisions", {"applied": ["x"], "discarded": [], "reset": []}),
        ("POST", f"/api/v1/ai/jobs/{queued}/cancel", None),
        ("POST", f"/api/v1/ai/jobs/{done}/retry", None),
        ("DELETE", "/api/v1/settings/caption-styles/style-1", None),
        ("DELETE", "/api/v1/settings/themes/theme-1", None),
    ]
    leaks = []
    for method, url, body in calls:
        res = api.request(method, url, json=body, headers=h)
        if res.status_code != 404 or victim["project"] in res.text or "비밀 자막" in res.text:
            leaks.append((method, url, res.status_code, res.text[:120]))
    upload = api.post(
        f"/api/v1/projects/{p}/media",
        params={"kind": "audio", "filename": "x.wav"},
        content=wav_bytes,
        headers={**h, "Content-Type": "audio/wav"},
    )
    if upload.status_code not in (403, 404):
        leaks.append(("POST", "media upload into another user's project", upload.status_code, upload.text[:120]))
    # The media list is filtered by RLS: another user's project looks exactly like one that does not exist.
    theirs = api.get(f"/api/v1/projects/{p}/media", headers=h)
    nowhere = api.get(f"/api/v1/projects/{uuid.uuid4()}/media", headers=h)
    assert (theirs.status_code, theirs.json()) == (nowhere.status_code, nowhere.json())
    assert m not in theirs.text
    # List routes with the owner's ids as filters return nothing of the owner's.
    jobs = api.get("/api/v1/ai/jobs", params={"project_id": p}, headers=h)
    assert jobs.status_code in (200, 404) and done not in jobs.text and queued not in jobs.text
    for url in ("/api/v1/projects", "/api/v1/ai/jobs", "/api/v1/settings"):
        res = api.get(url, headers=h)
        assert res.status_code == 200
        assert p not in res.text and done not in res.text and "내 스타일" not in res.text and "내 테마" not in res.text
    # Same local_id in the intruder's own space creates the intruder's row, not an overwrite.
    assert (
        api.put("/api/v1/settings/themes/theme-1", json={"name": "덮어쓰기", "theme": {}}, headers=h).status_code == 200
    )

    assert leaks == []
    assert _snapshot(engine, victim["uid"]) == before
    owner_view = api.get(f"/api/v1/tracks/{t}/cues", headers=victim["headers"]).json()
    assert [c["text"] for c in owner_view["cues"]] == ["비밀 자막"]
    themes = api.get("/api/v1/settings", headers=victim["headers"]).json()
    assert "덮어쓰기" not in json.dumps(themes, ensure_ascii=False)
