"""STEP 09-06: English recognition and two-speaker diarization on locally synthesized speech
(Windows TTS: Zira en-US, Heami ko-KR). Isolated API in the E2E container, test DB."""
import json
import uuid
from pathlib import Path

from sqlalchemy import create_engine

from app.core.config import get_settings
from tests.e2e_ai import Session, ffmpeg, make_user

d = Path("/tmp/s09")
# Two speakers alternating.
ffmpeg("-i", str(d / "zira_a.wav"), "-i", str(d / "heami_a.wav"), "-i", str(d / "zira_b.wav"), "-i", str(d / "heami_b.wav"),
       "-filter_complex", "[0][1][2][3]concat=n=4:v=0:a=1,aresample=16000", "-ac", "1", str(d / "two_speakers.wav"))
url = get_settings().database_url.get_secret_value()
assert url.endswith("_test")
uid, email = make_user(create_engine(url), "pw-s09")
s = Session("http://127.0.0.1:8001", email)
out = {}
for label, wav, lang, features in (
    ("english", "en_1.wav", "en", ["transcription"]),
    ("two speakers", "two_speakers.wav", "ko", ["transcription", "diarization"]),
):
    pid = s.project(label)
    media = s.upload(pid, d / wav).json()["id"]
    r = s.c.post(f"/api/v1/projects/{pid}/ai/jobs", headers=s.h, json={
        "media_id": media, "features": features, "source_language": lang, "idempotency_key": uuid.uuid4().hex})
    assert r.status_code == 201, (r.status_code, r.text[:300])
    job, _ = s.wait(r.json()["id"], timeout=900)
    res = s.c.get(f"/api/v1/ai/jobs/{job['id']}/result").json()
    cues = res.get("cues") or (res.get("payload") or {}).get("cues") or []
    out[label] = {"status": job["status"], "lang": lang, "speakers": sorted({c.get("speaker") for c in cues if c.get("speaker")}),
                  "cues": [(round(c["start"], 2), round(c["end"], 2), c.get("speaker"), c.get("text")) for c in cues]}
print(json.dumps(out, ensure_ascii=False, indent=1))
