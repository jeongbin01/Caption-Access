"""STEP 08: signed download links and what account deletion really removes.

- A link is bound to one media id and one expiry: an expired link with a correct signature, or a
  correct signature moved to another media id, is refused.
- Deleting an account leaves no row that belongs to the user in any table that has a user column,
  including AI jobs, AI results and usage records, and removes the stored file.
"""

import time
import uuid
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from sqlalchemy import Engine, text
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import get_settings
from app.services.media import sign_download
from app.storage import LocalStorage
from app.workers.ai_tasks import run_job
from tests.db.conftest import PASSWORD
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


def _upload(api: TestClient, owner: dict, wav: bytes) -> str:  # noqa: F811
    res = api.post(
        f"/api/v1/projects/{owner['project']}/media",
        params={"kind": "audio", "filename": "second.wav"},
        content=wav,
        headers={**owner["headers"], "Content-Type": "audio/wav"},
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


def test_signed_links_are_bound_to_media_and_expiry(api: TestClient, owner: dict, wav_bytes: bytes) -> None:  # noqa: F811
    settings = api.app.state.settings  # the test app's signing key
    first, second = owner["media"], _upload(api, owner, wav_bytes)
    link = api.get(f"/api/v1/media/{first}/download-url", headers=owner["headers"]).json()["url"]
    parts = urlsplit(link)
    query = {k: v[0] for k, v in parse_qs(parts.query).items()}
    assert api.get(f"{parts.path}?{parts.query}").status_code == 200

    # The same signature and expiry on another media id.
    moved = parts.path.replace(first, second)
    assert api.get(moved, params=query).status_code == 403
    # A correctly signed link whose time is up.
    past = int(time.time()) - 1
    expired = {"expires": past, "signature": sign_download(settings, uuid.UUID(first), past)}
    res = api.get(parts.path, params=expired)
    assert res.status_code == 403 and res.json()["error"]["code"] == "link_expired"
    # Extending the expiry without re-signing.
    assert api.get(parts.path, params={**query, "expires": int(query["expires"]) + 3600}).status_code == 403
    # The link never leaks through Referer.
    assert api.get(f"{parts.path}?{parts.query}").headers["referrer-policy"] == "no-referrer"


def test_account_deletion_leaves_no_user_rows(
    api: TestClient,
    owner: dict,  # noqa: F811
    provider: ScriptedProvider,  # noqa: F811
    queue: RecordingQueue,  # noqa: F811
    storage: LocalStorage,  # noqa: F811
    factory: sessionmaker[Session],  # noqa: F811
    engine: Engine,
) -> None:
    uid = owner["uid"]
    job = _create(api, owner).json()["id"]
    assert run_job(uuid.UUID(job), factory, storage, provider, get_settings()) == "needs-review"
    assert (
        api.put(
            "/api/v1/settings/themes/t1", json={"name": "테마", "theme": {"a": 1}}, headers=owner["headers"]
        ).status_code
        == 200
    )
    with engine.connect() as c:
        email = c.execute(text("select email from public.users where id = :u"), {"u": uid}).scalar_one()
        key = c.execute(
            text("select storage_path from public.media_assets where id = :m"), {"m": owner["media"]}
        ).scalar_one()
        # Every table with a user column, found from the catalog (new tables are covered too).
        columns = c.execute(
            text(
                "select table_name, column_name from information_schema.columns "
                "where table_schema = 'public' and column_name in ('owner_id', 'user_id') "
                "and table_name in (select table_name from information_schema.tables "
                "where table_schema = 'public' and table_type = 'BASE TABLE')"
            )
        ).all()

    def counts() -> dict[str, int]:
        with engine.connect() as c:
            return {
                f"{t}.{col}": c.execute(text(f"select count(*) from public.{t} where {col} = :u"), {"u": uid}).scalar()  # noqa: S608
                for t, col in columns
            }

    before = counts()
    assert len(before) >= 12, before
    for table in ("ai_jobs.owner_id", "ai_job_results.owner_id", "usage_records.owner_id", "media_assets.owner_id"):
        assert before.get(table, 0) >= 1, (table, before)
    assert storage.exists(key)

    res = api.request(
        "DELETE", "/api/v1/me", json={"confirm_email": email, "password": PASSWORD}, headers=owner["headers"]
    )
    assert res.status_code == 204, res.text

    after = counts()
    assert {k: v for k, v in after.items() if v} == {}
    with engine.connect() as c:
        assert c.execute(text("select count(*) from public.users where id = :u"), {"u": uid}).scalar() == 0
    assert not storage.exists(key)
