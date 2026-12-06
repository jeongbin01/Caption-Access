"""CC caption fusion end-to-end over real HTTP + Celery + installed models (not collected by pytest).

Same isolated setup as tests/e2e_ai.py (test DB, Redis DB 5, temp storage). Uses the STEP 01-04 test
files (/tmp/ko_speech.wav, /tmp/en_speech.wav, /tmp/dz, /tmp/se, /tmp/ms; docs/AI_SYSTEM.md).

    python -m tests.e2e_captions http://127.0.0.1:8001 /tmp            # all scenarios
    python -m tests.e2e_captions http://127.0.0.1:8001 /tmp broken     # worker with a broken sound/music model

For every job it checks the fused captions against the stage output stored next to them: every
speech cue, effect and music segment is represented once, nothing is invented, times stay inside the
media, ids are unique and stable when the stored result is fused again.
"""

import json
import sys
import time
import uuid
from pathlib import Path

from sqlalchemy import create_engine, text

from app.ai import fusion
from app.core.config import get_settings

try:
    from tests.e2e_ai import TERMINAL, Session, check, make_user
except ImportError:  # run from a copied file
    from e2e_ai import TERMINAL, Session, check, make_user  # type: ignore[no-redef]

ALL = ["transcription", "diarization", "sound-description", "music-description"]
CASES = [  # (label, file, features, language, what is in it)
    ("ko speech", "ko_speech.wav", ["transcription"], "auto", "real TTS"),
    ("en speech", "en_speech.wav", ["transcription"], "auto", "real TTS"),
    ("single speaker", "dz/single_ko.wav", ["transcription", "diarization"], "ko", "real TTS"),
    ("speaker switch", "dz/A_pitch_ko.wav", ["transcription", "diarization"], "ko", "TTS, 2nd voice pitch-shifted"),
    ("3 real speakers", "dz/C_real_3spk.wav", ["transcription", "diarization"], "en", "LibriVox (PD)"),
    ("effects only", "se/mixed_sequence.wav", ["sound-description", "music-description"], "ko", "CC0/PD sounds"),
    ("music only", "ms/multi_segments.wav", ["sound-description", "music-description"], "ko", "CC0/PD music"),
    ("speech + effects", "se/mixed_speech_effects.wav", ALL, "ko", "TTS + CC0 sounds (mixed)"),
    ("speech + music", "ms/speech_bgm_ko.wav", ALL, "ko", "TTS + PD music (mixed)"),
    ("speech + effects + music", "ms/speech_effects_music.wav", ALL, "ko", "TTS + CC0 + CC0 (mixed)"),
    ("silence", "se/neg_silence.wav", ALL, "ko", "digital silence"),
    ("background noise", "se/neg_background_noise.wav", ALL, "ko", "FFmpeg noise (synthetic)"),
]


def overlaps(a0: float, a1: float, b0: float, b1: float) -> bool:
    return min(a1, b1) - max(a0, b0) > 0


def request(s: Session, pid: str, mid: str, features: list[str], lang: str, key: str | None = None):  # noqa: ANN201
    return s.c.post(f"/api/v1/projects/{pid}/ai/jobs", headers=s.h, json={
        "media_id": mid, "features": features, "source_language": lang,
        "idempotency_key": key or uuid.uuid4().hex})  # fmt: skip


def wait_with_stages(s: Session, job_id: str, timeout: float = 900) -> tuple[dict, list[float], list[str]]:
    progress: list[float] = []
    stages: list[str] = []
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        job = s.c.get(f"/api/v1/ai/jobs/{job_id}").json()
        if job["progress"] is not None and (not progress or progress[-1] != job["progress"]):
            progress.append(job["progress"])
        if job.get("stage") and (not stages or stages[-1] != job["stage"]):
            stages.append(job["stage"])
        if job["status"] in TERMINAL:
            return job, progress, stages
        time.sleep(0.2)
    raise SystemExit(f"FAIL  job {job_id} did not finish in {timeout}s")


def verify(label: str, res: dict, duration: float) -> None:
    raw, caps, summary = res["items"], res["captions"], res["summary"]
    check(f"[{label}] fused captions stored", res["stages"]["captions"]["status"] == "ok" and summary is not None)
    ids = [c["id"] for c in caps]
    check(f"[{label}] unique ids, sorted, inside the media", len(ids) == len(set(ids))
          and [(c["start_ms"], c["kind"]) for c in caps] == sorted((c["start_ms"], c["kind"]) for c in caps)
          and all(0 <= c["start_ms"] < c["end_ms"] <= round(duration * 1000) + 1 for c in caps))  # fmt: skip
    # Nothing lost: every speech cue appears once with its text; every effect / music segment is covered.
    speech_raw = [r for r in raw if r["kind"] == "dialogue"]
    speech_caps = [c for c in caps if c["kind"] == "dialogue"]
    check(f"[{label}] every speech cue kept once", sorted(r["text"].strip() for r in speech_raw)
          == sorted(c["text"] for c in speech_caps))  # fmt: skip
    for r in (r for r in raw if r["kind"] == "effect"):
        hit = any(c["kind"] == "effect" and c["sound_key"] == r["sound_key"]
                  and overlaps(c["event_start"], c["event_end"] + 0.001, r["start"], r["end"]) for c in caps)  # fmt: skip
        check(f"[{label}] effect {r['sound_key']} {r['start']}-{r['end']} kept", hit)
    for r in (r for r in raw if r["kind"] == "music"):
        parts = [c for c in caps if c["kind"] == "music" and c["segment_start"] == round(r["start"], 3)]
        check(f"[{label}] music {r['start']}-{r['end']} has start/end markers", bool(parts)
              and parts[0]["start"] == round(r["start"], 3) and parts[-1]["end"] == round(r["end"], 3))  # fmt: skip
    # Nothing invented: every caption traces back to a stage result.
    check(f"[{label}] no caption without a source", all(c["source"] in ("speech", "sound-event", "music-detection")
                                                       and c["model"] for c in caps))  # fmt: skip
    # Idempotent: fusing the stored stage output again gives the same captions.
    again = fusion.fuse(raw, duration, summary["language"], res["stages"].get("transcription", {}).get("model"),
                        res["stages"].get("diarization", {}).get("model"))  # fmt: skip
    check(f"[{label}] re-fusing the stored result gives the same ids", [c["id"] for c in again] == ids)
    kinds = {k: sum(c["kind"] == k for c in caps) for k in ("dialogue", "effect", "music")}
    check(f"[{label}] summary counts match", summary["total"] == len(caps)
          and (summary["dialogue"], summary["effect"], summary["music"]) == tuple(kinds.values()))  # fmt: skip


def show(caps: list[dict], limit: int = 40) -> None:
    for c in caps[:limit]:
        flags = [i["code"] for i in c["issues"] if i["severity"] != "info"]
        print(f"        {c['start']:7.2f}-{c['end']:7.2f} {c['kind']:8s} {c['display_text'][:60]}"
              f"{'  ' + ','.join(flags) if flags else ''}")  # fmt: skip


def main(base: str, data: Path, mode: str) -> None:
    settings = get_settings()
    engine = create_engine(settings.database_url.get_secret_value())
    check("running against the test database", settings.database_url.get_secret_value().endswith("_test"))
    users = [make_user(engine, "cc"), make_user(engine, "cc2")]
    try:
        s = Session(base, users[0][1])
        if mode == "broken":
            pid = s.project("E2E cc broken")
            mid = s.upload(pid, data / "ms/speech_effects_music.wav").json()["id"]
            job, _, _ = wait_with_stages(s, request(s, pid, mid, ALL, "ko").json()["id"])
            res = s.c.get(f"/api/v1/ai/jobs/{job['id']}/result").json()
            check("broken tagging model -> partial result", job["status"] == "needs-review" and res["partial"]
                  and res["summary"]["result"] == "partial", str(res["summary"]))  # fmt: skip
            check("failed stages listed", res["summary"]["failed_stages"] == ["music-description", "sound-description"])
            check("speech + speakers fused", res["stages"]["captions"]["status"] == "ok"
                  and res["summary"]["dialogue"] > 0 and res["summary"]["speakers"] >= 1
                  and res["summary"]["effect"] == res["summary"]["music"] == 0)  # fmt: skip
            verify("broken", res, 21.32)
            pid = s.project("E2E cc broken tagging only")
            mid = s.upload(pid, data / "ms/music_piano.wav").json()["id"]
            job, _, _ = wait_with_stages(
                s, request(s, pid, mid, ["sound-description", "music-description"], "ko").json()["id"]
            )
            check("all requested stages failed -> job failed", job["status"] == "failed" and job["error_message"],
                  f"{job['status']} {job['error_code']}")  # fmt: skip
            return

        totals: dict[str, float] = {}
        for label, path, feats, lang, origin in CASES:
            pid = s.project(f"E2E cc {label}")
            mid = s.upload(pid, data / path).json()["id"]
            started = time.monotonic()
            r = request(s, pid, mid, feats, lang)
            check(f"[{label}] queued", r.status_code == 201, f"{r.status_code} {r.text[:100]}")
            job, progress, stages = wait_with_stages(s, r.json()["id"])
            wall = time.monotonic() - started
            check(f"[{label}] needs-review with real, rising progress", job["status"] == "needs-review"
                  and progress == sorted(progress) and progress[-1] == 1.0, f"{job['status']} {job['error_code']}")  # fmt: skip
            res = s.c.get(f"/api/v1/ai/jobs/{job['id']}/result").json()
            duration = res["summary"]["media_seconds"] if res["summary"] else 0
            verify(label, res, duration)
            st = res["stages"]
            sm, q = res["summary"], res["quality"]
            for k, v in st.items():
                totals[k] = totals.get(k, 0.0) + (v.get("seconds") or 0)
            totals["wall"] = totals.get("wall", 0.0) + wall
            totals["media"] = totals.get("media", 0.0) + duration
            print(f"      {label} ({origin}) media {duration:.1f}s wall {wall:.1f}s stages seen {stages}")
            print(f"        summary {json.dumps({k: sm[k] for k in ('result', 'total', 'dialogue', 'speakers', 'effect', 'music', 'needs_review', 'errors', 'warnings')})}"  # noqa: E501
                  f" quality {json.dumps(q['codes'], ensure_ascii=False)}")  # fmt: skip
            show(res["captions"], 40 if label == "speech + effects + music" else 6)
            if label in ("silence", "background noise"):
                check(f"[{label}] no invented captions", sm["total"] == 0 and sm["result"] == "empty", str(sm))
            if label == "speech + effects + music":
                check("all three kinds present together", sm["dialogue"] > 0 and sm["effect"] > 0 and sm["music"] > 0)
            if "diarization" in feats and sm["dialogue"]:
                check(f"[{label}] neutral speaker names", all(c["speaker"] is None or c["speaker"].startswith(("화자 ", "Speaker "))
                                                             for c in res["captions"]))  # fmt: skip
            with engine.connect() as c:
                row = c.execute(text("select jsonb_array_length(payload->'captions'), payload->'summary'->>'result' "
                                     "from ai_job_results where job_id = :j"), {"j": job["id"]}).one()  # fmt: skip
            check(f"[{label}] stored in PostgreSQL", row[0] == sm["total"] and row[1] == sm["result"], str(tuple(row)))
        print("      STAGE SECONDS: " + json.dumps({k: round(v, 1) for k, v in totals.items()}))

        # Duplicate requests: same idempotency key -> same job; a second job on the same project is refused.
        pid = s.project("E2E cc duplicate")
        mid = s.upload(pid, data / "ms/multi_segments.wav").json()["id"]
        key = uuid.uuid4().hex
        first = request(s, pid, mid, ["music-description"], "ko", key)
        again = request(s, pid, mid, ["music-description"], "ko", key)
        check("same key -> same job", again.status_code == 200 and again.json()["id"] == first.json()["id"])
        other = request(s, pid, mid, ["music-description"], "ko")
        check("second active job refused (409)", other.status_code == 409, str(other.status_code))
        jid = first.json()["id"]
        r = s.c.post(f"/api/v1/ai/jobs/{jid}/cancel", headers=s.h)
        check("cancel", r.status_code == 200 and r.json()["status"] == "canceled", str(r.status_code))
        r = s.c.post(f"/api/v1/ai/jobs/{jid}/retry", headers=s.h)
        check("retry", r.status_code == 200, str(r.status_code))
        job, _, _ = wait_with_stages(s, jid)
        res = s.c.get(f"/api/v1/ai/jobs/{jid}/result").json()
        check("retried job fused once", job["status"] == "needs-review" and res["summary"]["music"] > 0)
        with engine.connect() as c:
            n = c.execute(text("select count(*) from ai_job_results where job_id = :j"), {"j": jid}).scalar()
        check("one result row after cancel + retry", n == 1, str(n))

        # Damaged media: a clear failure.
        good = (data / "ms/music_piano.wav").read_bytes()
        broken = data / "cc_broken.wav"
        broken.write_bytes(good[:44] + bytes(range(256)) * 8)
        pid = s.project("E2E cc damaged")
        up = s.upload(pid, broken)
        if up.status_code == 201:
            job, _, _ = wait_with_stages(s, request(s, pid, up.json()["id"], ALL, "ko").json()["id"])
            check("damaged media -> failed with a message", job["status"] == "failed" and job["error_message"],
                  f"{job['status']} {job['error_code']}")  # fmt: skip
        else:
            check("damaged media rejected at upload", up.status_code in (400, 415, 422), str(up.status_code))

        # Another user cannot read the result.
        b = Session(base, users[1][1])
        check("other user: result hidden (404)", b.c.get(f"/api/v1/ai/jobs/{jid}/result").status_code == 404)
        check("other user: job hidden (404)", b.c.get(f"/api/v1/ai/jobs/{jid}").status_code == 404)
    finally:
        with engine.begin() as c:
            for uid, _ in users:
                c.execute(text("delete from public.users where id = :u"), {"u": uid})
        print("cleanup: test users removed from the test database")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "normal")
