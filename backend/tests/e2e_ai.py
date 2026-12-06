"""Speech-recognition end-to-end check over real HTTP + Celery + the installed model (not collected by pytest).

Runs against the TEST database with its own API and worker on a separate Redis DB, so the dev
worker never sees these tasks (see docs/AI_SYSTEM.md "검증"):

    export DATABASE_URL=<...>/caption_access_test REDIS_URL=redis://redis:6379/5 STORAGE_PATH=/tmp/e2e-storage
    uvicorn app.main:app --port 8001 &
    celery -A app.workers.celery_app worker --concurrency=1 &
    python -m tests.e2e_ai http://127.0.0.1:8001 ko.wav en.wav

Prints one line per check plus the recognized cues, exits non-zero on the first failure, and
removes its test users afterwards. Secrets are never printed.
"""

import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx
from sqlalchemy import create_engine, text

from app.core.config import get_settings
from app.core.security import hash_password

PASSWORD = "e2e-pass-12345"
TERMINAL = ("needs-review", "completed", "failed", "canceled")


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"{'PASS' if ok else 'FAIL'}  {name}{f' ({detail})' if detail else ''}", flush=True)
    if not ok:
        sys.exit(1)


def make_user(engine, label: str) -> tuple[uuid.UUID, str]:  # noqa: ANN001
    email = f"e2e-ai-{label}-{uuid.uuid4().hex[:8]}@example.com"
    with engine.begin() as c:
        uid = c.execute(
            text(
                "insert into public.users (email, password_hash, email_verified_at) values (:e, :h, now()) returning id"
            ),
            {"e": email, "h": hash_password(PASSWORD)},
        ).scalar_one()
        c.execute(text("insert into public.profiles (id, display_name) values (:u, 'E2E AI')"), {"u": uid})
    return uid, email


class Session:
    def __init__(self, base: str, email: str) -> None:
        self.c = httpx.Client(base_url=base, timeout=60)
        res = self.c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD})
        check(f"login {email.split('@')[0][:14]}…", res.status_code == 200, str(res.status_code))
        self.h = {"X-CSRF-Token": res.json()["csrf_token"]}
        settings = get_settings()
        for kind in ("ai_audio_upload", "ai_video_upload"):
            r = self.c.post("/api/v1/me/consents", headers=self.h, json={
                "consent_type": kind, "granted": True, "document_version": settings.upload_consent_version})  # fmt: skip
            assert r.status_code == 201, r.status_code

    def project(self, title: str) -> str:
        return self.c.post("/api/v1/projects", json={"title": title}, headers=self.h).json()["id"]

    def upload(self, pid: str, path: Path, kind: str = "audio", mime: str = "audio/wav") -> httpx.Response:
        return self.c.post(f"/api/v1/projects/{pid}/media", params={"kind": kind, "filename": path.name},
                           content=path.read_bytes(), headers={**self.h, "Content-Type": mime})  # fmt: skip

    def request(self, pid: str, media_id: str, language: str = "auto") -> httpx.Response:
        return self.c.post(f"/api/v1/projects/{pid}/ai/jobs", headers=self.h, json={
            "media_id": media_id, "features": ["transcription"], "source_language": language,
            "idempotency_key": uuid.uuid4().hex})  # fmt: skip

    def wait(self, job_id: str, timeout: float = 600) -> tuple[dict, list[float]]:
        seen: list[float] = []
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            job = self.c.get(f"/api/v1/ai/jobs/{job_id}").json()
            if job["progress"] is not None and (not seen or seen[-1] != job["progress"]):
                seen.append(job["progress"])
            if job["status"] in TERMINAL:
                return job, seen
            time.sleep(0.3)
        raise SystemExit(f"FAIL  job {job_id} did not finish in {timeout}s")


def ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", *args], check=True)  # noqa: S603,S607


def transcribe_case(s: Session, label: str, wav: Path, language: str = "auto") -> dict:
    pid = s.project(f"E2E {label}")
    r = s.upload(pid, wav)
    check(f"[{label}] upload", r.status_code == 201, str(r.status_code))
    media = r.json()
    started = time.monotonic()
    r = s.request(pid, media["id"], language)
    check(f"[{label}] job queued", r.status_code == 201 and r.json()["status"] == "queued", str(r.status_code))
    job, progress = s.wait(r.json()["id"])
    took = time.monotonic() - started
    check(f"[{label}] job reached needs-review", job["status"] == "needs-review",
          f"{job['status']} {job['error_code'] or ''}".strip())  # fmt: skip
    check(f"[{label}] progress is real and increasing", progress == sorted(progress) and progress[-1] == 1.0,
          f"{len(progress)} reports: {[round(p, 2) for p in progress[:6]]}…")  # fmt: skip
    result = s.c.get(f"/api/v1/ai/jobs/{job['id']}/result").json()
    items = result["items"]
    ok_times = all(0 <= c["start"] < c["end"] for c in items) and all(
        a["end"] <= b["start"] for a, b in zip(items, items[1:], strict=False)
    )
    check(f"[{label}] cues have ordered, non-overlapping timestamps", bool(items) and ok_times, f"{len(items)} cues")
    check(f"[{label}] word timestamps present", all(c["words"] for c in items))
    print(f"      model={result['provider']}/{result['model']} language={result['language']} "
          f"billed={job['billed_seconds']}s wall={took:.1f}s")  # fmt: skip
    for c in items:
        flag = " [검토 필요]" if c["needs_review"] else ""
        print(f"      {c['start']:6.2f} → {c['end']:6.2f}  score={c['confidence']}{flag}  {c['text']}")
    return {"job": job, "result": result, "project": pid, "media": media}


def main(base: str, ko: Path, en: Path) -> None:
    settings = get_settings()
    engine = create_engine(settings.database_url.get_secret_value())
    db_name = settings.database_url.get_secret_value().rsplit("/", 1)[-1]
    check("running against the test database", db_name.endswith("_test"), db_name)
    users = [make_user(engine, "a"), make_user(engine, "b")]
    try:
        run(base, users, ko, en, engine)
    finally:
        with engine.begin() as c:
            for uid, _ in users:
                c.execute(text("delete from public.users where id = :u"), {"u": uid})
        print("cleanup: test users removed from the test database")


def run(base: str, users, ko: Path, en: Path, engine) -> None:  # noqa: ANN001
    tmp = Path(tempfile.mkdtemp())
    anon = httpx.Client(base_url=base, timeout=30)
    check("AI status needs login", anon.get("/api/v1/ai/status").status_code == 401)
    a = Session(base, users[0][1])
    status = a.c.get("/api/v1/ai/status").json()
    ready = {f["id"]: f["ready"] for f in status["features"]}
    check("AI status: whisper available", status["available"] and status["provider"] == "whisper")
    # Only features with an installed model are offered; the rest stay "준비 중".
    offered = {k for k, v in ready.items() if v}
    not_built = {"translation", "correction", "sync"}
    check("features without a model are not offered", "transcription" in offered and not offered & not_built,
          str(sorted(offered)))  # fmt: skip

    ko_case = transcribe_case(a, "ko auto", ko)
    check("Korean detected", ko_case["result"]["language"] == "ko")
    en_case = transcribe_case(a, "en auto", en)
    check("English detected", en_case["result"]["language"] == "en")

    with engine.connect() as c:
        row = c.execute(text(
            "select r.provider, r.model, r.item_count, u.status, u.quantity_seconds from ai_job_results r "
            "join usage_records u on u.job_id = r.job_id where r.job_id = :j"), {"j": ko_case["job"]["id"]}).one()  # fmt: skip
    check("result + settled usage stored in PostgreSQL", row[3] == "settled" and row[2] > 0, f"{tuple(row)}")
    usage = a.c.get("/api/v1/ai/usage").json()
    check("usage API shows settled seconds", usage["settled_seconds"] >= row[4], str(usage))

    # Duplicate protection: same idempotency key returns the same job.
    pid = a.project("E2E idempotency")
    mid = a.upload(pid, en).json()["id"]
    key = uuid.uuid4().hex
    body = {"media_id": mid, "features": ["transcription"], "idempotency_key": key}
    first = a.c.post(f"/api/v1/projects/{pid}/ai/jobs", headers=a.h, json=body)
    again = a.c.post(f"/api/v1/projects/{pid}/ai/jobs", headers=a.h, json=body)
    check(
        "same idempotency key → same job (200)", again.status_code == 200 and again.json()["id"] == first.json()["id"]
    )
    second = a.request(pid, mid)
    check("second active job on a project refused (409)", second.status_code == 409, str(second.status_code))

    # Cancel while queued/running, then retry.
    r = a.c.post(f"/api/v1/ai/jobs/{first.json()['id']}/cancel", headers=a.h)
    check("cancel", r.status_code == 200 and r.json()["status"] == "canceled", str(r.status_code))
    time.sleep(2)
    with engine.connect() as c:
        st = c.execute(text("select coalesce(string_agg(status, ','), 'none') from usage_records where job_id = :j"),
                       {"j": first.json()["id"]}).scalar_one()  # fmt: skip
    check("canceled job holds no reserved usage", "reserved" not in st, st)
    r = a.c.post(f"/api/v1/ai/jobs/{first.json()['id']}/retry", headers=a.h)
    check("retry canceled job", r.status_code == 200 and r.json()["status"] == "queued", str(r.status_code))
    job, _ = a.wait(r.json()["id"])
    check("retried job completes", job["status"] == "needs-review", job["status"])
    with engine.connect() as c:
        n = c.execute(text("select count(*) from usage_records where job_id = :j"), {"j": job["id"]}).scalar_one()
    check("retry did not double-charge (one usage row)", n == 1, str(n))

    # Silence: VAD finds no speech → no invented captions.
    silent = tmp / "silence.wav"
    ffmpeg("-f", "lavfi", "-i", "anullsrc=r=16000:cl=mono", "-t", "8", str(silent))
    pid = a.project("E2E silence")
    mid = a.upload(pid, silent).json()["id"]
    job, _ = a.wait(a.request(pid, mid).json()["id"])
    items = a.c.get(f"/api/v1/ai/jobs/{job['id']}/result").json()["items"] if job["status"] == "needs-review" else None
    check(
        "silent file → no fabricated cues", job["status"] == "needs-review" and items == [], f"{job['status']} {items}"
    )

    # Damaged media: valid MP4 signature, body cut off → clear failure, usage released.
    good = tmp / "clip.mp4"
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=300:duration=5", "-f", "lavfi", "-i", "color=c=black:s=160x120:d=5",
           "-shortest", "-c:v", "libx264", "-c:a", "aac", str(good))  # fmt: skip
    broken = tmp / "broken.mp4"
    broken.write_bytes(good.read_bytes()[:3000])
    pid = a.project("E2E broken")
    up = a.upload(pid, broken, kind="video", mime="video/mp4")
    if up.status_code == 201:
        job, _ = a.wait(a.request(pid, up.json()["id"]).json()["id"])
        check("damaged media → failed with a readable error", job["status"] == "failed" and bool(job["error_message"]),
              f"{job['error_code']}: {job['error_message']}")  # fmt: skip
        with engine.connect() as c:
            st = c.execute(text("select count(*) from usage_records where job_id = :j and status = 'reserved'"),
                           {"j": job["id"]}).scalar_one()  # fmt: skip
        check("failed job holds no reserved usage", st == 0)
    else:
        check("damaged media rejected at upload", up.status_code in (400, 415, 422), str(up.status_code))

    # Another user can't see A's job or its result.
    b = Session(base, users[1][1])
    jid = ko_case["job"]["id"]
    check("other user: job hidden (404)", b.c.get(f"/api/v1/ai/jobs/{jid}").status_code == 404)
    check("other user: result hidden (404)", b.c.get(f"/api/v1/ai/jobs/{jid}/result").status_code == 404)
    r = b.c.post(f"/api/v1/ai/jobs/{jid}/cancel", headers=b.h)
    check("other user: cannot cancel (404)", r.status_code == 404, str(r.status_code))
    r = b.request(ko_case["project"], ko_case["media"]["id"])
    check("other user: cannot request AI on A's media", r.status_code == 404, str(r.status_code))
    r = a.c.post(f"/api/v1/projects/{pid}/ai/jobs", json={"media_id": mid, "features": ["transcription"]})
    check("request without CSRF token refused (403)", r.status_code == 403, str(r.status_code))


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), Path(sys.argv[3]))
