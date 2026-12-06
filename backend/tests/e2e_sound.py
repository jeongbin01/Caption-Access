"""Sound-event captions end-to-end over real HTTP + Celery + installed models (not collected by pytest).

Same isolated setup as tests/e2e_ai.py (test DB, Redis DB 5, temp storage). Needs the STEP 03 test
files and reference events (/tmp/se/*.wav, /tmp/se/ref.json).

    python -m tests.e2e_sound http://127.0.0.1:8001 /tmp/se            # all files + cancel/retry
    python -m tests.e2e_sound http://127.0.0.1:8001 /tmp/se broken     # worker with a broken sound model

Files with speech run the full pipeline (speech + speakers + sounds); the rest run sounds only.
A reference event is found when an effect cue with an accepted key overlaps it (±0.5 s).
"""

import json
import sys
import time
import uuid
from pathlib import Path

from sqlalchemy import create_engine, text

from app.core.config import get_settings

try:
    from tests.e2e_ai import Session, check, make_user
except ImportError:  # run from a copied file
    from e2e_ai import Session, check, make_user  # type: ignore[no-redef]

TOL = 0.5
WITH_SPEECH = ("mixed_speech_effects", "neg_speech_ko", "neg_speech_en")


def overlaps(a0: float, a1: float, b0: float, b1: float) -> bool:
    return min(a1, b1 + TOL) - max(a0, b0 - TOL) > 0


def request(s: Session, pid: str, mid: str, features: list[str]) -> str:
    r = s.c.post(f"/api/v1/projects/{pid}/ai/jobs", headers=s.h, json={
        "media_id": mid, "features": features, "source_language": "ko", "idempotency_key": uuid.uuid4().hex})  # fmt: skip
    check(f"job queued {features}", r.status_code == 201, f"{r.status_code} {r.text[:120]}")
    return r.json()["id"]


def main(base: str, folder: Path, mode: str) -> None:
    settings = get_settings()
    engine = create_engine(settings.database_url.get_secret_value())
    check("running against the test database", settings.database_url.get_secret_value().endswith("_test"))
    refs = json.loads((folder / "ref.json").read_text())
    users = [make_user(engine, "se")]
    try:
        s = Session(base, users[0][1])
        ready = {f["id"]: f["ready"] for f in s.c.get("/api/v1/ai/status").json()["features"]}
        check("sound-description offered as ready", ready["sound-description"], str(ready))
        if mode == "broken":
            pid = s.project("E2E se broken")
            mid = s.upload(pid, folder / "mixed_speech_effects.wav").json()["id"]
            job, _ = s.wait(request(s, pid, mid, ["transcription", "diarization", "sound-description"]))
            res = s.c.get(f"/api/v1/ai/jobs/{job['id']}/result").json()
            check("broken sound model -> partial success", job["status"] == "needs-review" and res["partial"],
                  json.dumps(res["stages"].get("sound-description"), ensure_ascii=False))  # fmt: skip
            check("speech + speakers kept", res["stages"]["transcription"]["status"] == "ok"
                  and res["stages"]["diarization"]["status"] == "ok" and res["item_count"] > 0
                  and all(c["kind"] == "dialogue" for c in res["items"]))  # fmt: skip
            with engine.connect() as c:
                rows = dict(c.execute(text("select feature, status from usage_records where job_id = :j"),
                                      {"j": job["id"]}).all())  # fmt: skip
            check("only sound usage released", rows == {"transcription": "settled", "diarization": "settled",
                                                         "sound-description": "released"}, str(rows))  # fmt: skip
            return

        found = n_ref = n_det = fp = 0
        for name, ref in refs.items():
            pid = s.project(f"E2E se {name}")
            mid = s.upload(pid, folder / f"{name}.wav").json()["id"]
            feats = (
                ["transcription", "diarization", "sound-description"] if name in WITH_SPEECH else ["sound-description"]
            )
            started = time.monotonic()
            job, progress = s.wait(request(s, pid, mid, feats))
            wall = time.monotonic() - started
            check(f"[{name}] needs-review, real progress", job["status"] == "needs-review"
                  and progress == sorted(progress) and progress[-1] == 1.0, f"{job['status']} {progress[:4]}…")  # fmt: skip
            res = s.c.get(f"/api/v1/ai/jobs/{job['id']}/result").json()
            effects = [c for c in res["items"] if c["kind"] == "effect"]
            check(f"[{name}] effect cues well-formed", all(
                0 <= c["start"] < c["end"] <= ref["duration"] + 0.5 and c["text"] and c["source"] == "sound-event"
                and c["labels"]["ko"] and c["labels"]["en"] and c["model"] for c in effects))  # fmt: skip
            n_det += len(effects)
            bad = [c for c in effects if not any(c["sound_key"] in k and overlaps(c["start"], c["end"], a, b)
                                                 for a, b, k in ref["events"])]  # fmt: skip
            fp += len(bad)
            missed = []
            for a, b, keys in ref["events"]:
                n_ref += 1
                if any(c["sound_key"] in keys and overlaps(c["start"], c["end"], a, b) for c in effects):
                    found += 1
                else:
                    missed.append(keys[0])
            st = res["stages"]
            times = " ".join(f"{k}={v.get('seconds')}s" for k, v in st.items())
            print(f"      {name:22s} {ref['kind']:9s} media {ref['duration']:5.1f}s wall {wall:5.1f}s [{times}] "
                  f"expect={[e[2][0] for e in ref['events']]} missed={missed}")  # fmt: skip
            for c in effects:
                tag = "FP " if c in bad else "ok "
                review = " 검토필요" if c["needs_review"] else ""
                print(f"        {tag}[{c['text']}] {c['start']:5.1f}-{c['end']:5.1f} score={c['confidence']} "
                      f"({c['source_class']}){review}")  # fmt: skip
            if name in WITH_SPEECH:
                speech = [c for c in res["items"] if c["kind"] == "dialogue"]
                check(f"[{name}] speech cues kept alongside effects", len(speech) > 0, f"{len(speech)} speech cues")
        p = (n_det - fp) / n_det if n_det else 0.0
        r = found / n_ref if n_ref else 0.0
        f1 = 2 * p * r / (p + r) if p + r else 0.0
        print(f"      TOTAL: found {found}/{n_ref} reference events, {n_det} effect cues, {fp} false positives "
              f"-> precision {p:.2f} recall {r:.2f} F1 {f1:.2f}")  # fmt: skip

        # Cancel right after queueing, then retry the same job.
        pid = s.project("E2E se cancel")
        mid = s.upload(pid, folder / "real_rain_thunder.wav").json()["id"]
        jid = request(s, pid, mid, ["sound-description"])
        r = s.c.post(f"/api/v1/ai/jobs/{jid}/cancel", headers=s.h)
        check("cancel sound job", r.status_code == 200 and r.json()["status"] == "canceled", str(r.status_code))
        r = s.c.post(f"/api/v1/ai/jobs/{jid}/retry", headers=s.h)
        check("retry canceled sound job", r.status_code == 200, str(r.status_code))
        job, _ = s.wait(jid)
        res = s.c.get(f"/api/v1/ai/jobs/{jid}/result").json()
        check("retried job produced effects once", job["status"] == "needs-review"
              and len({(c["start"], c["sound_key"]) for c in res["items"]}) == len(res["items"]) > 0)  # fmt: skip
        with engine.connect() as c:
            n = c.execute(text("select count(*) from usage_records where job_id = :j"), {"j": jid}).scalar()
            results = c.execute(text("select count(*) from ai_job_results where job_id = :j"), {"j": jid}).scalar()
        check("retry: one usage row, one result", n == 1 and results == 1, f"usage={n} results={results}")
    finally:
        with engine.begin() as c:
            for uid, _ in users:
                c.execute(text("delete from public.users where id = :u"), {"u": uid})
        print("cleanup: test users removed from the test database")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "normal")
