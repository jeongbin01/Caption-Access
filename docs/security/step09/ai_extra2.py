"""STEP 09-06: two-speaker diarization, same scenario as STEP 02 "speaker switch" (one TTS voice and
the same voice pitch-shifted down as the second speaker, alternating A B A B). Test DB only."""
import uuid
from pathlib import Path

from sqlalchemy import create_engine

from app.core.config import get_settings
from tests.e2e_ai import Session, ffmpeg, make_user

d = Path("/tmp/s09")
low = "asetrate=16000*0.75,aresample=16000,atempo=1.3333"
ffmpeg("-i", str(d / "ko_a.wav"), "-i", str(d / "ko_b.wav"), "-i", str(d / "ko_c.wav"), "-i", str(d / "ko_d.wav"),
       "-filter_complex", f"[1]{low}[b];[3]{low}[dd];[0][b][2][dd]concat=n=4:v=0:a=1", "-ac", "1", "-ar", "16000",
       str(d / "ko_switch.wav"))
url = get_settings().database_url.get_secret_value()
assert url.endswith("_test")
uid, email = make_user(create_engine(url), "pw-s09b")
s = Session("http://127.0.0.1:8001", email)
pid = s.project("two speakers (pitch)")
media = s.upload(pid, d / "ko_switch.wav").json()["id"]
r = s.c.post(f"/api/v1/projects/{pid}/ai/jobs", headers=s.h, json={
    "media_id": media, "features": ["transcription", "diarization"], "source_language": "ko",
    "idempotency_key": uuid.uuid4().hex})
assert r.status_code == 201, (r.status_code, r.text[:200])
job, _ = s.wait(r.json()["id"], timeout=900)
print("JOB", job["id"], job["status"])
