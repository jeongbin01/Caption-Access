"""Speaker diarization end-to-end over real HTTP + Celery + installed models (not collected by pytest).

Same isolated setup as tests/e2e_ai.py (test DB, Redis DB 5, temp storage). Needs the test files and
reference turns built by the STEP 02 builder (/tmp/dz/*.wav, /tmp/dz/ref.json).

    python -m tests.e2e_diarization http://127.0.0.1:8001 /tmp/dz            # normal run
    python -m tests.e2e_diarization http://127.0.0.1:8001 /tmp/dz broken     # worker with a broken model

Cue mapping accuracy = share of cues whose speaker matches the reference speaker that covers most of
the cue, under the best one-to-one label mapping. Prints results; exits non-zero on a failed check.
"""

import itertools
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


def ref_speaker(cue: dict, turns: list) -> str | None:
    cover: dict[str, float] = {}
    for s, e, k in turns:
        o = min(e, cue["end"]) - max(s, cue["start"])
        if o > 0:
            cover[k] = cover.get(k, 0) + o
    return max(cover, key=cover.get) if cover else None


def mapping_accuracy(items: list[dict], turns: list) -> tuple[float, int]:
    pairs = [(ref_speaker(c, turns), c["speaker"]) for c in items]
    refs = sorted({r for r, _ in pairs if r})
    hyps = sorted({h for _, h in pairs if h})
    best = 0
    for perm in itertools.permutations(hyps, min(len(hyps), len(refs))):
        m = dict(zip(perm, refs, strict=False))
        best = max(best, sum(1 for r, h in pairs if h and m.get(h) == r))
    return (best / len(pairs) if pairs else 0.0), len(pairs)


def run_case(s: Session, name: str, ref: dict, folder: Path) -> dict:
    pid = s.project(f"E2E dz {name}")
    media = s.upload(pid, folder / f"{name}.wav").json()
    r = s.c.post(f"/api/v1/projects/{pid}/ai/jobs", headers=s.h, json={
        "media_id": media["id"], "features": ["transcription", "diarization"], "idempotency_key": uuid.uuid4().hex})  # fmt: skip
    check(f"[{name}] job with diarization queued", r.status_code == 201, str(r.status_code))
    started = time.monotonic()
    job, progress = s.wait(r.json()["id"])
    wall = time.monotonic() - started
    check(f"[{name}] needs-review", job["status"] == "needs-review", f"{job['status']} {job['error_code'] or ''}")
    check(f"[{name}] progress real and increasing", progress == sorted(progress) and progress[-1] == 1.0,
          str([round(p, 2) for p in progress]))  # fmt: skip
    res = s.c.get(f"/api/v1/ai/jobs/{job['id']}/result").json()
    return {"job": job, "result": res, "wall": wall, "project": pid, "media": media}


def main(base: str, folder: Path, mode: str) -> None:
    settings = get_settings()
    engine = create_engine(settings.database_url.get_secret_value())
    db_name = settings.database_url.get_secret_value().rsplit("/", 1)[-1]
    check("running against the test database", db_name.endswith("_test"), db_name)
    refs = json.loads((folder / "ref.json").read_text())
    users = [make_user(engine, "dz")]
    try:
        s = Session(base, users[0][1])
        status = {f["id"]: f["ready"] for f in s.c.get("/api/v1/ai/status").json()["features"]}
        check("diarization offered as ready", status["diarization"] and status["transcription"])
        if mode == "broken":
            out = run_case(s, "single_en", refs["single_en"], folder)
            res = out["result"]
            check("broken diarization model → partial success", res["partial"] is True,
                  json.dumps(res["stages"].get("diarization"), ensure_ascii=False))  # fmt: skip
            check("speech cues kept", res["item_count"] > 0 and all(c["speaker"] is None for c in res["items"]),
                  f"{res['item_count']} cues")  # fmt: skip
            with engine.connect() as c:
                rows = dict(c.execute(text("select feature, status from usage_records where job_id = :j"),
                                      {"j": out["job"]["id"]}).all())  # fmt: skip
            check("diarization usage released, transcription settled",
                  rows == {"transcription": "settled", "diarization": "released"}, str(rows))  # fmt: skip
            return

        for name in ("single_en", "single_ko", "A_pitch_ko", "B_silence_gaps", "C_real_3spk", "B_overlap"):
            ref = refs[name]
            out = run_case(s, name, ref, folder)
            res, items = out["result"], out["result"]["items"]
            stage = res["stages"]["diarization"]
            acc, n = mapping_accuracy(items, ref["turns"])
            ref_spk = len({t[2] for t in ref["turns"]})
            print(f"      {ref['category']} | media {ref['duration']}s, wall {out['wall']:.1f}s | speakers {stage['speakers']}"
                  f"/{ref_spk} | cue mapping {acc:.0%} of {n} | uncertain {stage['uncertain_cues']} | overlap "
                  f"{stage['overlap_cues']} | {stage['model']}")  # fmt: skip
            for c in items:
                flags = "".join(f for f, on in ((" ?", c["speaker_uncertain"]), (" overlap", c["overlap"])) if on)
                print(f"        {c['start']:6.2f}-{c['end']:6.2f} [{c['speaker']}{flags}] ref={ref_speaker(c, ref['turns'])}"
                      f"  {c['text'][:60]}")  # fmt: skip
            check(f"[{name}] diarization stage ok", stage["status"] == "ok" and res["partial"] is False)
            check(f"[{name}] all labels SPEAKER_NN", all(c["speaker"] is None or c["speaker"].startswith("SPEAKER_")
                                                           for c in items))  # fmt: skip
            if name.startswith("single"):
                check(f"[{name}] one speaker found", stage["speakers"] == 1, str(stage["speakers"]))

        # Cancel while the diarization stage runs (progress past the transcription share).
        pid = s.project("E2E dz cancel")
        mid = s.upload(pid, folder / "C_real_3spk.wav").json()["id"]
        jid = s.c.post(f"/api/v1/projects/{pid}/ai/jobs", headers=s.h, json={
            "media_id": mid, "features": ["transcription", "diarization"]}).json()["id"]  # fmt: skip
        deadline = time.monotonic() + 300
        while time.monotonic() < deadline:
            job = s.c.get(f"/api/v1/ai/jobs/{jid}").json()
            if (job["progress"] or 0) >= 0.7 or job["status"] != "processing" and job["status"] != "queued":
                break
            time.sleep(0.1)
        at = job["progress"]
        r = s.c.post(f"/api/v1/ai/jobs/{jid}/cancel", headers=s.h)
        check("cancel during diarization stage", r.status_code == 200, f"progress at cancel {at}, {r.status_code}")
        time.sleep(8)
        with engine.connect() as c:
            st = c.execute(
                text("select string_agg(status, ',') from usage_records where job_id = :j"), {"j": jid}
            ).scalar()
            results = c.execute(text("select count(*) from ai_job_results where job_id = :j"), {"j": jid}).scalar()
        check("canceled job: no reserved usage, no result", "reserved" not in (st or "") and results == 0,
              f"usage={st} results={results}")  # fmt: skip
    finally:
        with engine.begin() as c:
            for uid, _ in users:
                c.execute(text("delete from public.users where id = :u"), {"u": uid})
        print("cleanup: test users removed from the test database")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "normal")
