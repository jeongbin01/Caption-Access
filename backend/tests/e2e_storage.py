"""Storage + AI-guard end-to-end check over real HTTP (not collected by pytest).

Run inside the api container against the TEST database, with a second API process:

    DATABASE_URL=<...>/caption_access_test STORAGE_PATH=/tmp/e2e-storage \
        uvicorn app.main:app --port 8001 &
    DATABASE_URL=<...>/caption_access_test python -m tests.e2e_storage http://127.0.0.1:8001

Prints one line per check and exits non-zero on the first failure. Secrets are never printed.
"""

import http.client
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path
from urllib.parse import urlsplit

import httpx
from sqlalchemy import create_engine, text

from app.core.config import get_settings
from app.core.security import hash_password
from app.services.media import sign_download

PASSWORD = "e2e-pass-12345"


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {name}{f' ({detail})' if detail else ''}")
    if not ok:
        sys.exit(1)


def main(base: str) -> None:
    settings = get_settings()
    engine = create_engine(settings.database_url.get_secret_value())
    email = f"e2e-{uuid.uuid4().hex[:8]}@example.com"
    with engine.begin() as c:
        uid = c.execute(
            text(
                "insert into public.users (email, password_hash, email_verified_at) values (:e, :h, now()) returning id"
            ),
            {"e": email, "h": hash_password(PASSWORD)},
        ).scalar_one()
        c.execute(text("insert into public.profiles (id, display_name) values (:u, 'E2E')"), {"u": uid})
    try:
        run(base, email, settings)
    finally:
        with engine.begin() as c:
            c.execute(text("delete from public.users where id = :u"), {"u": uid})
        print("cleanup: test user removed from the test database")


def run(base: str, email: str, settings) -> None:  # noqa: ANN001
    tmp = Path(tempfile.mkdtemp())
    wav = tmp / "tone.wav"
    subprocess.run(  # noqa: S603
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=440:duration=3",  # noqa: S607
         str(wav)],
        check=True,
    )  # fmt: skip
    body = wav.read_bytes()

    c = httpx.Client(base_url=base, timeout=30)
    res = c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
    check("login (HttpOnly cookie session)", res.status_code == 200, str(res.status_code))
    csrf = {"X-CSRF-Token": res.json()["csrf_token"]}
    pid = c.post("/api/v1/projects", json={"title": "E2E"}, headers=csrf).json()["id"]

    def upload(data: bytes, name: str = "tone.wav", mime: str = "audio/wav") -> httpx.Response:
        return c.post(f"/api/v1/projects/{pid}/media", params={"kind": "audio", "filename": name}, content=data,
                      headers={**csrf, "Content-Type": mime})  # fmt: skip

    r = upload(body)
    check("upload without consent is refused", r.status_code == 403 and r.json()["error"]["code"] == "consent_required")
    r = c.post("/api/v1/me/consents", headers=csrf,
               json={"consent_type": "ai_audio_upload", "granted": True, "document_version": "1999-01-01"})  # fmt: skip
    check("outdated consent version is refused", r.status_code == 409, str(r.status_code))
    r = c.post("/api/v1/me/consents", headers=csrf,
               json={"consent_type": "ai_audio_upload", "granted": True, "document_version": settings.upload_consent_version})  # fmt: skip
    check("current consent version recorded", r.status_code == 201, str(r.status_code))
    me = c.get("/api/v1/me").json()["consents"]["ai_audio_upload"]
    check("/me reports the upload consent version", me["document_version"] == settings.upload_consent_version)

    r = upload(b"<!doctype html><script>alert(1)</script>" + b" " * 100, "evil.wav")
    check("disguised file rejected", r.status_code == 415, str(r.status_code))
    r = c.post(
        f"/api/v1/projects/{pid}/media?kind=audio&filename=a.wav", content=body, headers={"Content-Type": "audio/wav"}
    )
    check("upload without CSRF token rejected", r.status_code == 403, str(r.status_code))

    # 500MB limit is enforced from Content-Length before any byte is read.
    u = urlsplit(base)
    conn = http.client.HTTPConnection(u.hostname, u.port, timeout=10)
    conn.putrequest("POST", f"/api/v1/projects/{pid}/media?kind=audio&filename=big.wav")
    conn.putheader("Content-Type", "audio/wav")
    conn.putheader("Content-Length", str(settings.max_upload_bytes + 1))
    conn.putheader("X-CSRF-Token", csrf["X-CSRF-Token"])
    conn.putheader("Cookie", "; ".join(f"{k}={v}" for k, v in c.cookies.items()))
    conn.endheaders()
    big = conn.getresponse()
    check(f"over {settings.max_upload_mb}MB rejected early", big.status == 413, str(big.status))
    conn.close()

    r = upload(body)
    check("real WAV upload", r.status_code == 201, str(r.status_code))
    media = r.json()
    days = (time.mktime(time.strptime(media["expires_at"][:19], "%Y-%m-%dT%H:%M:%S")) - time.time()) / 86400
    check("retention set to 7 days", 6.9 < days < 7.1, f"{days:.2f}d")
    listed = c.get(f"/api/v1/projects/{pid}/media").json()["items"]
    check("file listed for the project", [m["id"] for m in listed] == [media["id"]])

    link = c.get(f"/api/v1/media/{media['id']}/download-url").json()
    check("signed URL issued", link["expires_in"] == settings.download_url_expire_seconds)
    path = urlsplit(link["url"])
    anon = httpx.Client(base_url=base, timeout=30)  # the <video> element sends no auth header
    full = anon.get(f"{path.path}?{path.query}")
    check("signed URL plays without session", full.status_code == 200 and full.content == body)
    check("served inline with nosniff + sandbox CSP", full.headers.get("x-content-type-options") == "nosniff"
          and "sandbox" in full.headers.get("content-security-policy", ""))  # fmt: skip
    part = anon.get(f"{path.path}?{path.query}", headers={"Range": "bytes=0-99"})
    check("Range request (seeking) → 206", part.status_code == 206 and len(part.content) == 100)
    tampered = path.query.replace("signature=", "signature=AAAA")
    check("tampered signature rejected", anon.get(f"{path.path}?{tampered}").status_code == 403)
    past = int(time.time()) - 5
    expired = anon.get(
        path.path, params={"expires": past, "signature": sign_download(settings, uuid.UUID(media["id"]), past)}
    )
    check(
        "expired link rejected (link_expired)",
        expired.status_code == 403 and expired.json()["error"]["code"] == "link_expired",
    )
    renewed = c.get(f"/api/v1/media/{media['id']}/download-url").json()["url"]
    r2 = urlsplit(renewed)
    check(
        "renewed link works", anon.get(f"{r2.path}?{r2.query}", headers={"Range": "bytes=100-199"}).status_code == 206
    )

    status = c.get("/api/v1/ai/status").json()
    if status["available"]:
        # A model is installed: the AI pipeline itself is checked by tests/e2e_ai.py.
        check("AI status: provider reported", bool(status["provider"]), status["provider"])
    else:
        check("AI status: not available, no fake provider", status["provider"] is None)
        r = c.post(
            f"/api/v1/projects/{pid}/ai/jobs", json={"media_id": media["id"], "features": ["transcription"]},
            headers=csrf,
        )  # fmt: skip
        check(
            "AI job request refused while not ready",
            r.status_code == 503 and r.json()["error"]["code"] == "ai_unavailable",
        )
        check("no job created", c.get("/api/v1/ai/jobs").json()["items"] == [])

    r = c.delete(f"/api/v1/media/{media['id']}", headers=csrf)
    check("delete", r.status_code == 204, str(r.status_code))
    time.sleep(0.5)
    check("deleted file no longer served", anon.get(f"{r2.path}?{r2.query}").status_code == 404)
    check("list empty after delete", c.get(f"/api/v1/projects/{pid}/media").json()["items"] == [])


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8001")
