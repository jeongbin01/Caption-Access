"""STEP 09-06: structural checks of real AI results in the TEST database (no accuracy claims)."""
import collections
import json
import sys

from sqlalchemy import create_engine, text

from app.core.config import get_settings

url = get_settings().database_url.get_secret_value()
assert url.endswith("_test")
e = create_engine(url)
with e.connect() as c:
    rows = c.execute(text(
        "select r.job_id, r.kind, r.language, r.item_count, r.provider, r.model, r.payload, j.status, j.billed_seconds as media_seconds "
        "from public.ai_job_results r join public.ai_jobs j on j.id = r.job_id where r.job_id = any(:ids)"),
        {"ids": sys.argv[1:]}).mappings().all()
    usage = c.execute(text(
        "select job_id, feature, quantity_seconds, status from public.usage_records where job_id = any(:ids) order by job_id, feature"),
        {"ids": sys.argv[1:]}).all()
for r in rows:
    p = r["payload"]
    cues = p.get("cues") if isinstance(p, dict) else p
    print(f"job {str(r['job_id'])[:8]} status={r['status']} media_seconds={r['media_seconds']} kind={r['kind']} lang={r['language']} items={r['item_count']} provider={r['provider']} model={r['model']}")
    if not isinstance(cues, list):
        print("  payload keys:", list(p)[:10] if isinstance(p, dict) else type(p)); continue
    kinds = collections.Counter(q.get("kind") for q in cues)
    speakers = collections.Counter(q.get("speaker") for q in cues if q.get("kind") == "dialogue")
    bad_time = [q for q in cues if not (0 <= q["start"] < q["end"])]
    beyond = [q for q in cues if r["media_seconds"] and q["end"] > float(r["media_seconds"]) + 0.5]
    empty = [q for q in cues if not str(q.get("text", "")).strip()]
    order = all(a["start"] <= b["start"] for a, b in zip(cues, cues[1:]))
    dup = [k for k, n in collections.Counter((q.get("kind"), round(q["start"], 2), q.get("text")) for q in cues).items() if n > 1]
    same_track_overlap = []
    for kind in kinds:
        track = sorted((q for q in cues if q.get("kind") == kind), key=lambda q: q["start"])
        for a, b in zip(track, track[1:]):
            if b["start"] < a["end"] - 0.01 and (kind != "dialogue" or a.get("speaker") == b.get("speaker")):
                same_track_overlap.append((kind, a["start"], a["end"], b["start"]))
    print(f"  cues={len(cues)} kinds={dict(kinds)} speakers={dict(speakers)}")
    print(f"  invalid start/end={len(bad_time)} beyond media={len(beyond)} empty={len(empty)} sorted={order} duplicates={len(dup)} same-speaker/same-track overlaps={len(same_track_overlap)}")
    print(f"  span {min(q['start'] for q in cues):.2f}s .. {max(q['end'] for q in cues):.2f}s")
    for q in cues[:12]:
        print(f"   {q['start']:6.2f}-{q['end']:6.2f} {q.get('kind'):9} {str(q.get('speaker') or ''):10} {str(q.get('text'))[:60]}")
for u in usage:
    print("usage", str(u[0])[:8], u[1], u[2], u[3])
