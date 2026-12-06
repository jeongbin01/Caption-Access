"""AI pipeline performance measurement (STEP 07). Not collected by pytest; TEST database only.

Real path: HTTP API -> Redis DB 5 -> Celery worker -> test DB. Nothing is mocked.

    # inside a worker-image container whose env points at caption_access_test + Redis DB 5:
    python -m tests.perf_ai sample /perf/samples.csv &              # in the WORKER container
    python -m tests.perf_ai run http://API:8001 out.json a.m4a ...  # anywhere that reaches the API
    python -m tests.perf_ai report out.json worker.log samples.csv  # joins the three

`sample` records every 0.25 s: cgroup memory (whole container), the summed and largest RSS of
celery processes, and cgroup CPU time. `run` uploads each file, requests full CC (speech, speakers,
sound, music), waits for the job and stores job/result/latency data. `report` prints per-job
stage timings (from the worker's "timings" log line), memory and CPU for the job's time window.
No secrets are printed.
"""

import json
import os
import re
import statistics
import sys
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from tests.e2e_ai import TERMINAL, Session, make_user

ALL = ["transcription", "diarization", "sound-description", "music-description"]
MIME = {".m4a": "audio/mp4", ".wav": "audio/wav", ".mp3": "audio/mpeg", ".mp4": "video/mp4"}
CG = Path("/sys/fs/cgroup")


# ---------------------------------------------------------------- sampler (worker container)
def _celery_rss_kb() -> tuple[int, int, int]:
    total = largest = count = 0
    for d in Path("/proc").iterdir():
        if not d.name.isdigit():
            continue
        try:
            cmd = (d / "cmdline").read_bytes()
            if b"celery" not in cmd:
                continue
            for line in (d / "status").read_text().splitlines():
                if line.startswith("VmRSS:"):
                    kb = int(line.split()[1])
                    total += kb
                    largest = max(largest, kb)
                    count += 1
                    break
        except OSError:
            continue
    return total, largest, count


def _cpu_usec() -> int:
    for line in (CG / "cpu.stat").read_text().splitlines():
        if line.startswith("usage_usec"):
            return int(line.split()[1])
    return 0


def sample(out: Path, interval: float = 0.25) -> None:
    with out.open("a", encoding="utf-8") as f:
        while True:
            total, largest, n = _celery_rss_kb()
            mem = int((CG / "memory.current").read_text())
            f.write(f"{time.time():.3f},{mem},{total},{largest},{n},{_cpu_usec()}\n")
            f.flush()
            time.sleep(interval)


# ---------------------------------------------------------------- runner (API side)
def get(s: Session, url: str):  # noqa: ANN201
    """GET that renews the session like the browser does (access tokens last 15 minutes)."""
    res = s.c.get(url)
    if res.status_code == 401:
        r = s.c.post("/api/v1/auth/refresh", headers=s.h)
        assert r.status_code == 200, r.status_code
        s.h = {"X-CSRF-Token": r.json()["csrf_token"]}
        res = s.c.get(url)
    return res


def wait(s: Session, job_id: str, timeout: float) -> tuple[dict, list[float]]:
    latencies: list[float] = []
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        t0 = time.perf_counter()
        job = get(s, f"/api/v1/ai/jobs/{job_id}").json()
        latencies.append((time.perf_counter() - t0) * 1000)
        if job["status"] in TERMINAL:
            return job, latencies
        time.sleep(0.5)
    raise SystemExit(f"FAIL  job {job_id} did not finish in {timeout}s")


def submit(s: Session, path: Path, language: str) -> dict:
    get(s, "/api/v1/ai/usage")  # renews the session first if needed (uploads are POSTs)
    pid = s.project(f"perf {path.stem}")
    r = s.upload(pid, path, kind="video" if path.suffix == ".mp4" else "audio", mime=MIME.get(path.suffix, "audio/wav"))
    assert r.status_code == 201, r.status_code
    t0 = time.time()
    r = s.c.post(f"/api/v1/projects/{pid}/ai/jobs", headers=s.h, json={
        "media_id": r.json()["id"], "features": ALL, "source_language": language, "idempotency_key": uuid.uuid4().hex})  # fmt: skip
    assert r.status_code == 201, (r.status_code, r.text[:200])
    return {"file": path.name, "job_id": r.json()["id"], "requested_at": t0}


def collect(s: Session, entry: dict, timeout: float) -> dict:
    job, lat = wait(s, entry["job_id"], timeout)
    entry["finished_seen_at"] = time.time()
    entry["status"] = job["status"]
    entry["error_code"] = job["error_code"]
    entry["billed_seconds"] = job["billed_seconds"]
    entry["created_at"], entry["started_at"], entry["finished_at"] = (
        job["created_at"],
        job["started_at"],
        job["finished_at"],
    )
    entry["poll_ms"] = lat
    if job["status"] == "needs-review":
        res = get(s, f"/api/v1/ai/jobs/{job['id']}/result").json()
        entry["summary"] = res.get("summary")
        entry["stages"] = res.get("stages")
        entry["captions"] = len(res.get("captions") or [])
    return entry


def run(base: str, out: Path, files: list[Path], reps: int, language: str, timeout: float) -> None:
    from sqlalchemy import create_engine

    from app.core.config import get_settings

    url = get_settings().database_url.get_secret_value()
    if not url.endswith("_test"):
        raise SystemExit("refusing: not the test database")
    engine = create_engine(url)
    _, email = make_user(engine, "perf")
    s = Session(base, email)
    results = json.loads(out.read_text()) if out.exists() else []
    for rep in range(reps):
        for path in files:
            entry = collect(s, submit(s, path, language), timeout)
            entry["rep"] = rep
            results.append(entry)
            out.write_text(json.dumps(results, ensure_ascii=False, indent=1))
            print(f"{path.name} rep{rep}: {entry['status']} wall={entry['finished_seen_at'] - entry['requested_at']:.1f}s "
                  f"captions={entry.get('captions')}", flush=True)  # fmt: skip


def _engine():  # noqa: ANN202
    from sqlalchemy import create_engine

    from app.core.config import get_settings

    url = get_settings().database_url.get_secret_value()
    if not url.endswith("_test"):
        raise SystemExit("refusing: not the test database")
    return create_engine(url)


def _usage_rows(engine, job_id: str) -> list[tuple[str, str, int]]:  # noqa: ANN001
    from sqlalchemy import text

    with engine.connect() as c:
        return [tuple(r) for r in c.execute(text(
            "select feature, status, quantity_seconds from public.usage_records where job_id = :j order by feature"
        ), {"j": job_id}).all()]  # fmt: skip


def load(base: str, out: Path, files: list[Path], users: int, timeout: float) -> None:
    """`users` different accounts request full CC at the same moment; checks timing, isolation and billing."""
    import threading
    from concurrent.futures import ThreadPoolExecutor

    engine = _engine()
    sessions = [Session(base, make_user(engine, "load")[1]) for _ in range(users)]
    prepared = []
    for i, s in enumerate(sessions):
        path = files[i % len(files)]
        pid = s.project(f"load {path.stem}")
        r = s.upload(pid, path, kind="audio", mime=MIME.get(path.suffix, "audio/wav"))
        assert r.status_code == 201, r.status_code
        prepared.append((s, pid, r.json()["id"], path))
    gate = threading.Barrier(len(prepared))

    def fire(item: tuple) -> dict:
        s, pid, media_id, path = item
        gate.wait()
        t0 = time.time()
        r = s.c.post(f"/api/v1/projects/{pid}/ai/jobs", headers=s.h, json={
            "media_id": media_id, "features": ALL, "source_language": "auto", "idempotency_key": uuid.uuid4().hex})  # fmt: skip
        assert r.status_code == 201, (r.status_code, r.text[:200])
        return {"file": path.name, "job_id": r.json()["id"], "requested_at": t0,
                "request_ms": round((time.time() - t0) * 1000, 1)}  # fmt: skip

    with ThreadPoolExecutor(len(prepared)) as ex:
        entries = list(ex.map(fire, prepared))
    with ThreadPoolExecutor(len(prepared)) as ex:
        entries = list(ex.map(lambda pair: collect(pair[0], pair[1], timeout), zip(sessions, entries, strict=True)))
    for i, (s, e) in enumerate(zip(sessions, entries, strict=True)):
        other = entries[(i + 1) % len(entries)]["job_id"]
        get(s, "/api/v1/ai/usage")
        e["other_result_status"] = s.c.get(f"/api/v1/ai/jobs/{other}/result").status_code if len(entries) > 1 else None
        e["usage"] = _usage_rows(engine, e["job_id"])
        e["usage_ok"] = (
            len(e["usage"]) == len(ALL)
            and all(st == "settled" and q == e["billed_seconds"] for _, st, q in e["usage"])
        ) if e["status"] == "needs-review" else None  # fmt: skip
        e.pop("poll_ms_raw", None)
    out.write_text(json.dumps(entries, ensure_ascii=False, indent=1))
    for e in entries:
        lat = e["poll_ms"]
        print(f"{e['file']} {e['status']} queue={(_ts(e['started_at']) or 0) - (_ts(e['created_at']) or 0):.1f}s "
              f"job={(_ts(e['finished_at']) or 0) - (_ts(e['started_at']) or 0):.1f}s request={e['request_ms']}ms "
              f"poll_median={statistics.median(lat):.1f}ms poll_max={max(lat):.1f}ms other_result={e['other_result_status']} "
              f"usage_ok={e['usage_ok']}", flush=True)  # fmt: skip


def dupes(base: str, path: Path) -> None:
    """One user: a second request for the same project is refused; the same idempotency key returns the same job."""
    engine = _engine()
    s = Session(base, make_user(engine, "dupe")[1])
    pid = s.project("dupe")
    media_id = s.upload(pid, path, kind="audio", mime=MIME.get(path.suffix, "audio/wav")).json()["id"]
    body = {"media_id": media_id, "features": ALL, "source_language": "auto", "idempotency_key": uuid.uuid4().hex}
    first = s.c.post(f"/api/v1/projects/{pid}/ai/jobs", headers=s.h, json=body)
    again = s.c.post(f"/api/v1/projects/{pid}/ai/jobs", headers=s.h, json=body)
    other = s.c.post(f"/api/v1/projects/{pid}/ai/jobs", headers=s.h, json={**body, "idempotency_key": uuid.uuid4().hex})
    print(f"first={first.status_code} same_key={again.status_code} same_job={first.json()['id'] == again.json()['id']} "
          f"new_key={other.status_code} code={other.json().get('error', {}).get('code')}")  # fmt: skip
    job = collect(s, {"file": path.name, "job_id": first.json()["id"], "requested_at": time.time()}, 900)
    with _engine().connect() as c:
        from sqlalchemy import text

        jobs = c.execute(text("select count(*) from public.ai_jobs where project_id = :p"), {"p": pid}).scalar()
    print(f"status={job['status']} jobs_in_project={jobs} usage={_usage_rows(engine, job['job_id'])}")


# ---------------------------------------------------------------- fault scenarios (STEP 07-05)
FLAGS = Path("/perf/flags")


def _ask_host(action: str, timeout: float = 300) -> None:
    """Asks the host-side driver to do `action` (restart worker, stop Redis …) and waits until it's done."""
    FLAGS.mkdir(exist_ok=True)
    (FLAGS / f"{action}.request").write_text(str(time.time()))
    done = FLAGS / f"{action}.done"
    end = time.monotonic() + timeout
    while not done.exists():
        if time.monotonic() > end:
            raise SystemExit(f"FAIL  host did not do {action}")
        time.sleep(0.5)
    done.rename(FLAGS / f"{action}.done.{int(time.time())}")


def _job(s: Session, job_id: str) -> dict:
    return get(s, f"/api/v1/ai/jobs/{job_id}").json()


def _wait_progress(s: Session, job_id: str, at_least: float, timeout: float = 900) -> dict:
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        job = _job(s, job_id)
        if job["status"] == "processing" and (job["progress"] or 0) >= at_least:
            return job
        if job["status"] in TERMINAL:
            raise SystemExit(f"FAIL  job ended ({job['status']}) before progress {at_least}")
        time.sleep(0.5)
    raise SystemExit("FAIL  progress timeout")


def _result_rows(engine, job_id: str) -> int:  # noqa: ANN001
    from sqlalchemy import text

    with engine.connect() as c:
        return c.execute(text("select count(*) from public.ai_job_results where job_id = :j"), {"j": job_id}).scalar()


def faults(base: str, scenario: str, short: Path, long: Path) -> None:  # noqa: C901, PLR0915
    engine = _engine()

    def new_job(s: Session, path: Path) -> str:
        return submit(s, path, "auto")["job_id"]

    def show(label: str, s: Session, job_id: str) -> dict:
        job = _job(s, job_id)
        print(f"{label}: status={job['status']} code={job['error_code']} attempts={job['attempts']} "
              f"progress={job['progress']} billed={job['billed_seconds']} usage={_usage_rows(engine, job_id)} "
              f"results={_result_rows(engine, job_id)}", flush=True)  # fmt: skip
        return job

    a = Session(base, make_user(engine, "fault")[1])
    if scenario == "cancel":
        # queued: a second account's job waits behind the first one (one worker process)
        b = Session(base, make_user(engine, "fault")[1])
        first, queued = new_job(a, long), new_job(b, short)
        time.sleep(1)
        print("queued before cancel:", _job(b, queued)["status"])
        r = b.c.post(f"/api/v1/ai/jobs/{queued}/cancel", headers=b.h)
        print("cancel queued ->", r.status_code)
        # running: cancel mid-way, time how long the worker takes to stop
        at = float(os.environ.get("PERF_CANCEL_AT", "0.75"))  # 0.75: inside diarization (after Whisper)
        print("progress at cancel:", _wait_progress(a, first, at)["progress"])
        r = a.c.post(f"/api/v1/ai/jobs/{first}/cancel", headers=a.h)
        print(f"cancel running -> {r.status_code} at {datetime.now(UTC).strftime('%H:%M:%S.%f')[:-3]} UTC", flush=True)
        time.sleep(20)  # the worker notices at its next progress report; then the queued (canceled) job is skipped
        show("running job after cancel", a, first)
        show("queued job after cancel", b, queued)
        # retry the canceled running job: must complete once, charging once
        r = a.c.post(f"/api/v1/ai/jobs/{first}/retry", headers=a.h)
        print("retry ->", r.status_code, r.json().get("status"))
        collect(a, {"file": long.name, "job_id": first, "requested_at": time.time()}, 1800)
        show("retried job", a, first)
    elif scenario == "worker-restart":
        job_id = new_job(a, long)
        _wait_progress(a, job_id, 0.3)
        print("progress before restart:", _job(a, job_id)["progress"], flush=True)
        _ask_host("restart-worker")
        time.sleep(5)
        show("after worker restart (before recovery)", a, job_id)
        _ask_host("recover-stale", timeout=600)  # host waits past the stale threshold, then runs the beat task
        show("after recovery", a, job_id)
        collect(a, {"file": long.name, "job_id": job_id, "requested_at": time.time()}, 1800)
        show("finished", a, job_id)
    elif scenario == "duplicate-delivery":
        job_id = new_job(a, short)
        _wait_progress(a, job_id, 0.05)
        _ask_host(f"send-task-{job_id}")  # a second copy of the same Celery message while it runs
        collect(a, {"file": short.name, "job_id": job_id, "requested_at": time.time()}, 900)
        show("finished", a, job_id)
    elif scenario == "redis-outage":
        # Needs the perf containers on the dedicated, non-persistent ca-perf-redis (never the dev Redis).
        b = Session(base, make_user(engine, "fault")[1])
        running = new_job(a, long)
        _wait_progress(a, running, 0.05)
        waiting = new_job(b, short)  # its message sits in Redis behind the running job
        time.sleep(2)
        print("waiting job before outage:", _job(b, waiting)["status"])
        _ask_host("stop-redis")
        t0 = time.perf_counter()
        ready = a.c.get("/api/v1/health/ready")
        print(f"ready while Redis down -> {ready.status_code} in {(time.perf_counter() - t0) * 1000:.0f} ms")
        pid = a.project("while redis down")
        media = a.upload(pid, short, kind="audio", mime=MIME.get(short.suffix, "audio/wav"))
        t0 = time.perf_counter()
        r = a.c.post(f"/api/v1/projects/{pid}/ai/jobs", headers=a.h, json={
            "media_id": media.json()["id"], "features": ALL, "source_language": "auto",
            "idempotency_key": uuid.uuid4().hex})  # fmt: skip
        print(f"request while Redis down -> {r.status_code} in {(time.perf_counter() - t0) * 1000:.0f} ms")
        if r.status_code < 300:
            show("job requested while Redis down", a, r.json()["id"])
        _ask_host("start-redis")  # tmpfs Redis comes back empty: the waiting job's message is gone
        print("ready after restart ->", a.c.get("/api/v1/health/ready").status_code)
        collect(a, {"file": long.name, "job_id": running, "requested_at": time.time()}, 1800)
        show("job that was running during the outage", a, running)
        time.sleep(30)
        show("waiting job (message lost) 30 s after the worker is free", b, waiting)
        _ask_host("recover-stale", timeout=600)
        show("waiting job after recover_stale", b, waiting)
        end = time.monotonic() + 600
        while _job(b, waiting)["status"] not in TERMINAL and time.monotonic() < end:
            time.sleep(2)
        show("waiting job final", b, waiting)
        after = new_job(a, short)
        collect(a, {"file": short.name, "job_id": after, "requested_at": time.time()}, 600)
        show("new job after Redis is back", a, after)
    elif scenario == "storage":
        pid = a.project("missing file")
        media = a.upload(pid, short, kind="audio", mime=MIME.get(short.suffix, "audio/wav")).json()
        from sqlalchemy import text

        with engine.connect() as c:
            key = c.execute(
                text("select storage_path from public.media_assets where id = :m"), {"m": media["id"]}
            ).scalar()
        (FLAGS / "storage.key").write_text(key)
        _ask_host("hide-file")
        r = a.c.post(f"/api/v1/projects/{pid}/ai/jobs", headers=a.h, json={
            "media_id": media["id"], "features": ALL, "source_language": "auto"})  # fmt: skip
        job = collect(a, {"file": short.name, "job_id": r.json()["id"], "requested_at": time.time()}, 300)
        show("job with unreadable file", a, job["job_id"])
        _ask_host("unhide-file")
    elif scenario == "timeout":
        job_id = new_job(a, long)
        collect(a, {"file": long.name, "job_id": job_id, "requested_at": time.time()}, 900)
        show("job over the time limit", a, job_id)
    else:
        raise SystemExit(f"unknown scenario {scenario}")


# ---------------------------------------------------------------- report
def _ts(iso: str | None) -> float | None:
    if not iso:
        return None
    from datetime import datetime

    return datetime.fromisoformat(iso).timestamp()


def worker_timings(log: str) -> dict[str, dict[str, float]]:
    found: dict[str, dict[str, float]] = {}
    for m in re.finditer(r"AI job id=([0-9a-f-]{36}) timings (.+)", log):
        found[m.group(1)] = {k: float(v) for k, v in (kv.split("=") for kv in m.group(2).split())}
    return found


def load_samples(path: Path) -> list[tuple[float, int, int, int, int, int]]:
    rows = []
    for line in path.read_text().splitlines():
        p = line.split(",")
        if len(p) == 6:
            rows.append((float(p[0]), int(p[1]), int(p[2]), int(p[3]), int(p[4]), int(p[5])))
    return rows


def window(samples: list, t0: float, t1: float) -> dict[str, float]:
    w = [r for r in samples if t0 <= r[0] <= t1]
    if len(w) < 2:
        return {}
    mib = 1024 * 1024
    return {
        "cg_peak_mib": max(r[1] for r in w) / mib,
        "rss_peak_mib": max(r[2] for r in w) / 1024,
        "rss_avg_mib": statistics.fmean(r[2] for r in w) / 1024,
        "rss_child_peak_mib": max(r[3] for r in w) / 1024,
        "cpu_cores_avg": (w[-1][5] - w[0][5]) / 1e6 / max(w[-1][0] - w[0][0], 1e-6),
    }


def report(out: Path, log_path: Path, samples_path: Path) -> None:
    results = json.loads(out.read_text())
    timings = worker_timings(log_path.read_text(errors="replace"))
    samples = load_samples(samples_path) if samples_path.exists() else []
    rows = []
    for e in results:
        t = timings.get(e["job_id"], {})
        started, finished = _ts(e.get("started_at")), _ts(e.get("finished_at"))
        dur = (e.get("summary") or {}).get("duration") or e.get("billed_seconds") or 0
        res = window(samples, started, finished) if started and finished else {}
        row = {
            "file": e["file"], "rep": e.get("rep"), "status": e["status"], "media_s": dur,
            "queue_s": round(started - _ts(e["created_at"]), 2) if started else None,
            "job_s": round(finished - started, 2) if started and finished else None,
            **{k: t.get(k) for k in ("download", "extract", "transcription", "diarization", "transcription+diarization", "tagging", "captions", "save", "total")},
            "rtf": round(t["total"] / dur, 3) if t.get("total") and dur else None,
            "captions": e.get("captions"),
            "poll_ms_median": round(statistics.median(e["poll_ms"]), 1) if e.get("poll_ms") else None,
            "poll_ms_max": round(max(e["poll_ms"]), 1) if e.get("poll_ms") else None,
            **{k: round(v, 2) for k, v in res.items()},
        }  # fmt: skip
        rows.append(row)
    print(json.dumps(rows, ensure_ascii=False, indent=1))


# ---------------------------------------------------------------- one model, fresh process
def _hwm_mib() -> float:
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmHWM:"):
            return int(line.split()[1]) / 1024
    return 0.0


def bench(kind: str, wav: Path, threads: int) -> None:
    """Load one model in this (fresh) process, run it once on `wav`; print time, peak RSS and an output hash.

    The hash compares results across settings or code changes (same hash = same output)."""
    import hashlib

    from app.core.config import get_settings

    s = get_settings()
    models = Path(s.ai_model_dir)
    noop = lambda _v: None  # noqa: E731
    base = _hwm_mib()
    t0 = time.perf_counter()
    if kind == "whisper":
        from app.ai.providers.whisper import WhisperProvider

        p = WhisperProvider(s.whisper_model, s.whisper_device, s.whisper_compute_type, threads, models)
        p._load()  # noqa: SLF001
        load = time.perf_counter() - t0
        t1 = time.perf_counter()
        out = p.transcribe(wav, "auto", noop)
        digest = json.dumps([(c.start, c.end, c.text) for c in out.segments], ensure_ascii=False)
    elif kind == "diarization":
        from app.ai.diarization import SherpaDiarizationProvider

        p = SherpaDiarizationProvider(models, s.diarization_embedding, s.diarization_threshold,
                                      s.diarization_num_speakers, threads)  # fmt: skip
        p._engine()  # noqa: SLF001
        load = time.perf_counter() - t0
        t1 = time.perf_counter()
        turns = p.diarize_here(wav, noop)  # in this process: its memory is what we measure
        digest = json.dumps([(round(t.start, 3), round(t.end, 3), t.speaker) for t in turns])
    elif kind in ("tagging", "tagging-ffmpeg"):
        from app.ai import sound_events
        from app.ai.sound_events import CedProvider

        if kind == "tagging-ffmpeg":  # the previous reader: decode the WAV again with FFmpeg (A/B comparison)
            import subprocess

            import numpy as np

            def ffmpeg_read(audio: Path) -> object:
                cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-i", str(audio), "-ac", "1", "-ar", "16000",
                       "-f", "s16le", "-"]  # fmt: skip
                raw = subprocess.run(cmd, capture_output=True, check=True, timeout=600).stdout  # noqa: S603
                return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0

            sound_events.read_samples = ffmpeg_read

        p = CedProvider(models, s.sound_provider.split("-", 1)[1], threads)
        p._engine()  # noqa: SLF001
        load = time.perf_counter() - t0
        t1 = time.perf_counter()
        tag = p.analyze(wav, noop)
        digest = tag.scores.round(5).tobytes().hex()
    else:
        raise SystemExit(f"unknown model kind {kind}")
    run_s = time.perf_counter() - t1
    print(json.dumps({"kind": kind, "file": wav.name, "threads": threads, "load_s": round(load, 2),
                      "run_s": round(run_s, 2), "peak_rss_mib": round(_hwm_mib(), 1), "start_rss_mib": round(base, 1),
                      "output_sha256": hashlib.sha256(digest.encode()).hexdigest()[:16]}))  # fmt: skip


def _rss_mib() -> float:
    for line in Path("/proc/self/status").read_text().splitlines():
        if line.startswith("VmRSS:"):
            return int(line.split()[1]) / 1024
    return 0.0


def chain(wav: Path, trim: bool) -> None:
    """Whisper -> diarization -> tagging in one process like the worker; RSS after each step and peak.

    With `trim`, glibc's malloc_trim(0) runs after each stage (returns freed heap to the OS)."""
    import ctypes

    from app.ai.diarization import SherpaDiarizationProvider
    from app.ai.providers.whisper import WhisperProvider
    from app.ai.sound_events import CedProvider
    from app.core.config import get_settings

    s = get_settings()
    models = Path(s.ai_model_dir)
    libc = ctypes.CDLL("libc.so.6")
    noop = lambda _v: None  # noqa: E731
    marks = {}

    def mark(name: str) -> None:
        if trim:
            libc.malloc_trim(0)
        marks[name] = (round(_rss_mib(), 1), round(_hwm_mib(), 1))

    w = WhisperProvider(s.whisper_model, s.whisper_device, s.whisper_compute_type, s.whisper_cpu_threads, models)
    d = SherpaDiarizationProvider(models, s.diarization_embedding, s.diarization_threshold,
                                  s.diarization_num_speakers, s.diarization_threads)  # fmt: skip
    t = CedProvider(models, s.sound_provider.split("-", 1)[1], s.sound_threads)
    w._load(), d._engine(), t._engine()  # noqa: SLF001
    mark("models")
    import hashlib

    def digest(obj: object) -> str:  # same output with and without trim -> same digest
        return hashlib.sha256(repr(obj).encode()).hexdigest()[:12]

    t0 = time.perf_counter()
    steps: dict[str, float] = {}
    transcript = w.transcribe(wav, "auto", noop)
    steps["whisper"] = round(time.perf_counter() - t0, 1)
    mark("after_whisper")
    turns = d.diarize_here(wav, noop)
    steps["diarization"] = round(time.perf_counter() - t0 - sum(steps.values()), 1)
    mark("after_diarization")
    tags = t.analyze(wav, noop)
    steps["tagging"] = round(time.perf_counter() - t0 - sum(steps.values()), 1)
    mark("after_tagging")
    hashes = {"whisper": digest([(g.start, g.end, g.text) for g in transcript.segments]), "diarization": digest(turns),
              "tagging": digest(tags.scores.tolist() if hasattr(tags.scores, "tolist") else tags)}  # fmt: skip
    print(json.dumps({"file": wav.name, "trim": trim, "seconds": round(time.perf_counter() - t0, 1), "steps": steps,
                      "rss_mib_after(rss,peak)": marks, "hashes": hashes}))  # fmt: skip


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "sample":
        sample(Path(sys.argv[2]))
    elif cmd == "run":
        reps = int(os.environ.get("PERF_REPS", "1"))
        language = os.environ.get("PERF_LANGUAGE", "auto")
        timeout = float(os.environ.get("PERF_TIMEOUT", "3600"))
        run(sys.argv[2], Path(sys.argv[3]), [Path(p) for p in sys.argv[4:]], reps, language, timeout)
    elif cmd == "report":
        report(Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4]))
    elif cmd == "bench":
        bench(sys.argv[2], Path(sys.argv[3]), int(sys.argv[4]))
    elif cmd == "load":
        # load BASE OUT USERS FILE...
        timeout = float(os.environ.get("PERF_TIMEOUT", "3600"))
        load(sys.argv[2], Path(sys.argv[3]), [Path(p) for p in sys.argv[5:]], int(sys.argv[4]), timeout)
    elif cmd == "dupes":
        dupes(sys.argv[2], Path(sys.argv[3]))
    elif cmd == "chain":
        chain(Path(sys.argv[2]), sys.argv[3] == "trim")
    elif cmd == "faults":
        faults(sys.argv[2], sys.argv[3], Path(sys.argv[4]), Path(sys.argv[5]))
    else:
        raise SystemExit(__doc__)
