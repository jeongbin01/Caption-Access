"""Music captions end-to-end over real HTTP + Celery + installed models (not collected by pytest).

Same isolated setup as tests/e2e_ai.py (test DB, Redis DB 5, temp storage). Needs the STEP 04 test
files and reference intervals (/tmp/ms/*.wav, /tmp/ms/ref.json; see docs/AI_SYSTEM.md).

    python -m tests.e2e_music http://127.0.0.1:8001 /tmp/ms            # all files + cancel/retry + damaged file
    python -m tests.e2e_music http://127.0.0.1:8001 /tmp/ms broken     # worker with a broken sound/music model

Files with speech run the full pipeline (speech + speakers + sounds + music); the rest run sounds + music,
so every job also proves that one tagging run serves both stages. A reference music segment is found when
a music cue overlaps it; a music cue overlapping no reference is a false positive.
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
FULL = ["transcription", "diarization", "sound-description", "music-description"]
TAGGING = ["sound-description", "music-description"]


def overlaps(a0: float, a1: float, b0: float, b1: float, tol: float = 0.0) -> bool:
    return min(a1, b1 + tol) - max(a0, b0 - tol) > 0


def request(s: Session, pid: str, mid: str, features: list[str]) -> str:
    r = s.c.post(f"/api/v1/projects/{pid}/ai/jobs", headers=s.h, json={
        "media_id": mid, "features": features, "source_language": "ko", "idempotency_key": uuid.uuid4().hex})  # fmt: skip
    check(f"job queued {features}", r.status_code == 201, f"{r.status_code} {r.text[:120]}")
    return r.json()["id"]


def usage_rows(engine, job_id: str) -> dict[str, str]:  # noqa: ANN001
    with engine.connect() as c:
        return dict(c.execute(text("select feature, status from usage_records where job_id = :j"), {"j": job_id}).all())


def main(base: str, folder: Path, mode: str) -> None:
    settings = get_settings()
    engine = create_engine(settings.database_url.get_secret_value())
    check("running against the test database", settings.database_url.get_secret_value().endswith("_test"))
    refs = json.loads((folder / "ref.json").read_text())
    users = [make_user(engine, "mu")]
    try:
        s = Session(base, users[0][1])
        ready = {f["id"]: f["ready"] for f in s.c.get("/api/v1/ai/status").json()["features"]}
        check("music-description offered as ready", ready["music-description"], str(ready))
        if mode == "broken":
            pid = s.project("E2E music broken")
            mid = s.upload(pid, folder / "speech_effects_music.wav").json()["id"]
            job, _ = s.wait(request(s, pid, mid, FULL))
            res = s.c.get(f"/api/v1/ai/jobs/{job['id']}/result").json()
            st = res["stages"]
            check("broken tagging model -> partial success", job["status"] == "needs-review" and res["partial"],
                  json.dumps({k: st[k].get("error_code") for k in TAGGING}, ensure_ascii=False))  # fmt: skip
            check("music and sound stages failed with their own codes",
                  st["music-description"]["error_code"] == "music_detection_failed"
                  and st["sound-description"]["error_code"] == "sound_detection_failed")  # fmt: skip
            check("speech + speakers kept", st["transcription"]["status"] == "ok" and st["diarization"]["status"] == "ok"
                  and res["item_count"] > 0 and all(c["kind"] == "dialogue" for c in res["items"]))  # fmt: skip
            rows = usage_rows(engine, job["id"])
            check("only sound + music usage released", rows == {"transcription": "settled", "diarization": "settled",
                  "sound-description": "released", "music-description": "released"}, str(rows))  # fmt: skip
            return

        found = n_ref = n_det = fp = 0
        s_err: list[float] = []
        e_err: list[float] = []
        totals: dict[str, float] = {}
        for name, ref in refs.items():
            pid = s.project(f"E2E music {name}")
            mid = s.upload(pid, folder / f"{name}.wav").json()["id"]
            feats = FULL if ref["speech"] else TAGGING
            started = time.monotonic()
            job, progress = s.wait(request(s, pid, mid, feats))
            wall = time.monotonic() - started
            check(f"[{name}] needs-review, real progress", job["status"] == "needs-review"
                  and progress == sorted(progress) and progress[-1] == 1.0, f"{job['status']} {progress[:4]}…")  # fmt: skip
            res = s.c.get(f"/api/v1/ai/jobs/{job['id']}/result").json()
            st = res["stages"]
            check(f"[{name}] one tagging run for sound + music", st["music-description"]["status"] == "ok"
                  and st["music-description"]["shared_tagging"] and st["sound-description"]["status"] == "ok"
                  and st["music-description"]["tagging_seconds"] == st["sound-description"]["tagging_seconds"])  # fmt: skip
            music = [c for c in res["items"] if c["kind"] == "music"]
            check(f"[{name}] music cues well-formed", all(
                0 <= c["start"] < c["end"] <= ref["duration"] + 0.01 and c["text"] and c["source"] == "music-detection"
                and c["labels"]["ko"] and c["labels"]["en"] and c["model"] and c["model_version"]
                and c["markers"]["start"]["ko"] == "음악 시작" and isinstance(c["needs_review"], bool)
                for c in music))  # fmt: skip
            check(f"[{name}] no duplicate music cues", len({(c["start"], c["end"]) for c in music}) == len(music)
                  and all(a["end"] <= b["start"] for a, b in zip(music, music[1:], strict=False)))  # fmt: skip
            n_det += len(music)
            bad = [c for c in music if not any(overlaps(c["start"], c["end"], a, b) for a, b in ref["music"])]
            fp += len(bad)
            missed = []
            for a, b in ref["music"]:
                n_ref += 1
                hits = [c for c in music if overlaps(c["start"], c["end"], a, b)]
                if hits:
                    found += 1
                    s_err.append(abs(min(c["start"] for c in hits) - a))
                    e_err.append(abs(max(c["end"] for c in hits) - b))
                else:
                    missed.append([a, b])
            for k, v in st.items():
                totals[k] = totals.get(k, 0.0) + (v.get("seconds") or 0.0)
            totals["wall"] = totals.get("wall", 0.0) + wall
            totals["media"] = totals.get("media", 0.0) + ref["duration"]
            times = " ".join(f"{k}={v.get('seconds')}s" for k, v in st.items())
            print(f"      {name:22s} {ref['kind']:9s} media {ref['duration']:5.1f}s wall {wall:5.1f}s [{times}] "
                  f"expect={ref['music']} missed={missed}")  # fmt: skip
            for c in music:
                tag = "FP " if c in bad else "ok "
                extra = (
                    (f" inst={c['instrument_class']}:{c['instrument_score']}" if c["instrument_class"] else "")
                    + (" 배경음악후보" if c["background_candidate"] else "")
                    + (" 검토필요" if c["needs_review"] else "")
                )
                print(f"        {tag}[{c['text']}] {c['start']:6.2f}-{c['end']:6.2f} score={c['confidence']}{extra}")
            effects = [c for c in res["items"] if c["kind"] == "effect"]
            for a, b, keys in ref["effects"]:
                hit = any(c["sound_key"] in keys and overlaps(c["start"], c["end"], a, b, TOL) for c in effects)
                print(f"        effect {keys[0]} {a}-{b}: {'found' if hit else 'missed'}")
            if ref["speech"]:
                speech = [c for c in res["items"] if c["kind"] == "dialogue"]
                check(f"[{name}] speech cues kept alongside music", len(speech) > 0, f"{len(speech)} speech cues")
            rows = usage_rows(engine, job["id"])
            check(f"[{name}] usage settled per feature", set(rows.values()) == {"settled"} and set(rows) == set(feats))
        p = (n_det - fp) / n_det if n_det else 0.0
        r = found / n_ref if n_ref else 0.0
        f1 = 2 * p * r / (p + r) if p + r else 0.0
        print(f"      TOTAL: found {found}/{n_ref} reference segments, {n_det} music cues, {fp} false positives "
              f"-> precision {p:.2f} recall {r:.2f} F1 {f1:.2f}; start err mean {sum(s_err) / len(s_err):.2f}s "
              f"max {max(s_err):.2f}s, end err mean {sum(e_err) / len(e_err):.2f}s max {max(e_err):.2f}s")  # fmt: skip
        print("      STAGE SECONDS: " + json.dumps({k: round(v, 1) for k, v in totals.items()}))

        # Cancel right after queueing, then retry the same job.
        pid = s.project("E2E music cancel")
        mid = s.upload(pid, folder / "multi_segments.wav").json()["id"]
        jid = request(s, pid, mid, ["music-description"])
        r = s.c.post(f"/api/v1/ai/jobs/{jid}/cancel", headers=s.h)
        check("cancel music job", r.status_code == 200 and r.json()["status"] == "canceled", str(r.status_code))
        time.sleep(2)
        check("canceled music job holds no reserved usage", "reserved" not in usage_rows(engine, jid).values())
        r = s.c.post(f"/api/v1/ai/jobs/{jid}/retry", headers=s.h)
        check("retry canceled music job", r.status_code == 200, str(r.status_code))
        job, _ = s.wait(jid)
        res = s.c.get(f"/api/v1/ai/jobs/{jid}/result").json()
        check("retried job produced music once", job["status"] == "needs-review"
              and [c["kind"] for c in res["items"]] == ["music"] * 3, str([c["kind"] for c in res["items"]]))  # fmt: skip
        with engine.connect() as c:
            n = c.execute(text("select count(*) from usage_records where job_id = :j"), {"j": jid}).scalar()
            results = c.execute(text("select count(*) from ai_job_results where job_id = :j"), {"j": jid}).scalar()
        check("retry: one usage row, one result", n == 1 and results == 1, f"usage={n} results={results}")

        # Damaged media: WAV header, body cut and garbled -> clear failure (or refused at upload), nothing reserved.
        good = (folder / "music_piano.wav").read_bytes()
        broken = folder.parent / "ms_broken.wav"
        broken.write_bytes(good[:44] + bytes(range(256)) * 8)
        pid = s.project("E2E music damaged")
        up = s.upload(pid, broken)
        if up.status_code == 201:
            job, _ = s.wait(request(s, pid, up.json()["id"], TAGGING))
            res = s.c.get(f"/api/v1/ai/jobs/{job['id']}/result").json() if job["status"] == "needs-review" else None
            ok = job["status"] == "failed" or (
                res is not None and not [c for c in res["items"] if c["kind"] == "music"]
            )
            check("damaged media -> failed or no invented music", ok, f"{job['status']} {job.get('error_code')}")
            check("damaged media holds no reserved usage", "reserved" not in usage_rows(engine, job["id"]).values())
        else:
            check("damaged media rejected at upload", up.status_code in (400, 415, 422), str(up.status_code))
    finally:
        with engine.begin() as c:
            for uid, _ in users:
                c.execute(text("delete from public.users where id = :u"), {"u": uid})
        print("cleanup: test users removed from the test database")


if __name__ == "__main__":
    main(sys.argv[1], Path(sys.argv[2]), sys.argv[3] if len(sys.argv) > 3 else "normal")
