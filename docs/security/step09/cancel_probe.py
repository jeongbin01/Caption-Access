"""STEP 09 마무리: 실행 중인 AI 작업을 단계별로 취소하고, 자식·고아 프로세스와 임시 파일, 사용량 정산을 확인합니다.

E2E 컨테이너(ca-pw) 안에서만 실행합니다: API :8001(테스트 DB) + 같은 컨테이너의 Celery 워커(pw@).
    docker cp docs/security/step09/cancel_probe.py ca-pw:/tmp/ && docker exec ca-pw sh -c 'cd /app && python /tmp/cancel_probe.py'
"""

import os
import time
import uuid
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import create_engine, text

from app.core.config import get_settings
from tests.e2e_ai import Session, ffmpeg, make_user

RESULTS: list[tuple[str, bool, str]] = []
REACT: list[tuple[str, float, float | None, float]] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    RESULTS.append((name, ok, detail))
    print(("PASS  " if ok else "FAIL  ") + name + (f"  ({detail})" if detail else ""), flush=True)


def procs() -> list[dict]:
    out = []
    for pid in os.listdir("/proc"):
        if not pid.isdigit() or int(pid) == os.getpid():
            continue
        try:
            cmd = Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace").strip()
            stat = Path(f"/proc/{pid}/stat").read_text()
        except OSError:
            continue
        rest = stat[stat.rfind(")") + 2 :].split()
        out.append({"pid": int(pid), "state": rest[0], "ppid": int(rest[1]), "cmd": cmd})
    return out


def ai_children() -> list[dict]:
    return [p for p in procs() if "app.ai.diarization" in p["cmd"] or p["cmd"].startswith("ffmpeg")]


def snapshot(label: str) -> None:
    ps = procs()
    zombies = [p for p in ps if p["state"] == "Z"]
    print(f"--- 프로세스 {label}: 전체 {len(ps)}, 좀비 {len(zombies)}")
    for p in ps:
        print(f"    {p['pid']:>6} ppid={p['ppid']:<6} {p['state']} {p['cmd'][:110]}")


def cancel_at(s: Session, engine, pid: str, media: str, stage: str, features: list[str]) -> str:  # noqa: ANN001
    r = s.c.post(f"/api/v1/projects/{pid}/ai/jobs", headers=s.h, json={
        "media_id": media, "features": features, "source_language": "ko",
        "idempotency_key": uuid.uuid4().hex})  # fmt: skip
    assert r.status_code == 201, (r.status_code, r.text[:200])
    jid = r.json()["id"]
    end = time.monotonic() + 900
    seen_child = 0
    job = {}
    while time.monotonic() < end:
        job = s.c.get(f"/api/v1/ai/jobs/{jid}").json()
        seen_child = max(seen_child, len([p for p in ai_children() if "app.ai.diarization" in p["cmd"]]))
        if job["status"] == "processing" and job.get("stage") == stage and (stage != "diarization" or seen_child):
            break
        if job["status"] not in ("queued", "processing"):
            break
        time.sleep(0.3)
    check(f"[{stage}] 해당 단계에서 실행 중", job.get("status") == "processing" and job.get("stage") == stage,
          f"status={job.get('status')} stage={job.get('stage')} progress={job.get('progress')}")
    if stage == "diarization":
        check("[diarization] 화자 분리 자식 프로세스가 실제로 떠 있었음", seen_child >= 1, f"max={seen_child}")
    time.sleep(1.0)
    t_cancel = datetime.now(UTC)
    r = s.c.post(f"/api/v1/ai/jobs/{jid}/cancel", headers=s.h)
    api_ms = (datetime.now(UTC) - t_cancel).total_seconds() * 1000
    check(f"[{stage}] 취소 요청 200·canceled", r.status_code == 200 and r.json()["status"] == "canceled",
          str(r.status_code))
    t0 = time.monotonic()
    left: list[dict] = []
    while time.monotonic() - t0 < 30:  # the worker notices within one progress report (<= 1 s for diarization)
        left = ai_children()
        if not left:
            break
        time.sleep(0.2)
    child_s = (datetime.now(UTC) - t_cancel).total_seconds()
    check(f"[{stage}] 취소 후 AI 자식 프로세스 0", not left, f"취소 요청부터 {child_s:.2f}s 안에 확인, 남음 {len(left)}")
    # Wait for the worker to log the cancel and finish cleanup.
    log = Path("/tmp/pw-worker.log")
    end = time.monotonic() + 120
    while time.monotonic() < end and f"id={jid} canceled while running" not in log.read_text(errors="replace"):
        time.sleep(0.5)
    line = next((ln for ln in log.read_text(errors="replace").splitlines()
                 if f"id={jid} canceled while running" in ln), "")
    react = None
    if line:  # "[2026-12-05 16:59:05,746: INFO/..." (UTC in the container)
        logged = datetime.strptime(line[1:24], "%Y-%m-%d %H:%M:%S,%f").replace(tzinfo=UTC)
        react = (logged - t_cancel).total_seconds()
    check(f"[{stage}] 워커가 실행 중 취소를 감지(로그)", bool(line),
          f"취소 API 응답 {api_ms:.0f}ms, 워커 감지까지 {react:.2f}s" if react is not None else "로그 없음")
    REACT.append((stage, api_ms, react, child_s))
    time.sleep(3.0)  # give a late save every chance to happen
    job = s.c.get(f"/api/v1/ai/jobs/{jid}").json()
    res = s.c.get(f"/api/v1/ai/jobs/{jid}/result")
    with engine.connect() as c:
        stored = c.execute(text("select count(*) from public.ai_job_results where job_id = :j"), {"j": jid}).scalar()
    check(f"[{stage}] 취소 뒤 결과 저장 없음(상태 canceled 유지, 결과 행 0, 결과 API 비성공)",
          job["status"] == "canceled" and stored == 0 and res.status_code >= 400,
          f"status={job['status']} results={stored} GET result={res.status_code}")
    work = [p.name for p in Path("/tmp").glob(f"ai-{jid}-*")]
    check(f"[{stage}] 작업 임시 폴더 정리됨(/tmp/ai-{jid[:8]}…)", not work, ",".join(work))
    return jid


def main() -> None:
    url = get_settings().database_url.get_secret_value()
    if not url.endswith("_test"):
        raise SystemExit("refusing: not the test database")
    engine = create_engine(url)
    d = Path("/tmp/s09")
    long_wav = d / "cancel_long.wav"
    if not long_wav.exists():  # about 3 min: long enough to cancel inside each stage
        ffmpeg("-stream_loop", "11", "-i", str(d / "ko_switch.wav"), "-ac", "1", "-ar", "16000", str(long_wav))
    snapshot("시작 전")
    uid, email = make_user(engine, "pw-s09cancel")
    s = Session("http://127.0.0.1:8001", email)
    pid = s.project("cancel probe")
    media = s.upload(pid, long_wav).json()["id"]
    jobs = [
        cancel_at(s, engine, pid, media, "transcription", ["transcription"]),
        cancel_at(s, engine, pid, media, "diarization", ["transcription", "diarization"]),
    ]
    snapshot("취소 뒤")
    ps = procs()
    zombies = [p for p in ps if p["state"] == "Z"]
    check("좀비 프로세스 0", not zombies, str([(p["pid"], p["cmd"][:40]) for p in zombies]))
    orphans = [p for p in ps if p["ppid"] in (0, 1) and p["pid"] != 1 and p["cmd"] and "sh -c" not in p["cmd"]]
    check("고아 프로세스(PID 1에 입양된 AI·ffmpeg) 0",
          not [p for p in orphans if "app.ai" in p["cmd"] or p["cmd"].startswith("ffmpeg")],
          str([(p["pid"], p["cmd"][:60]) for p in orphans]))
    with engine.connect() as c:
        rows = c.execute(text(
            "select job_id, feature, status, count(*) n, coalesce(sum(quantity_seconds),0) q from public.usage_records "
            "where owner_id = :u group by job_id, feature, status order by job_id"), {"u": uid}).all()  # fmt: skip
    print("--- 사용량 기록:", [(str(r.job_id)[:8], r.feature, r.status, r.n, r.q) for r in rows])
    by_job = {j: [r for r in rows if str(r.job_id) == j] for j in jobs}
    for j, rs in by_job.items():
        feats = [r.feature for r in rs]
        check(f"취소 작업 {j[:8]} 사용량: reserved·settled 없음(모두 released), 기능별 행 1개(중복 정산 없음)",
              bool(rs) and all(r.status == "released" and r.n == 1 for r in rs) and len(feats) == len(set(feats)),
              str([(r.feature, r.status, r.n, r.q) for r in rs]))
    usage = s.c.get("/api/v1/ai/usage").json()
    print("--- /ai/usage:", usage)
    with engine.begin() as c:  # test account only
        c.execute(text("delete from public.users where id = :u"), {"u": uid})
    for stage, api_ms, react, child_s in REACT:
        print(f"--- 반응 시간 [{stage}]: 취소 API {api_ms:.0f}ms, 워커 감지 {react}s, 자식 프로세스 0 확인 {child_s:.2f}s")
    failed = [n for n, ok, _ in RESULTS if not ok]
    print(f"# 결과: {len(RESULTS) - len(failed)}/{len(RESULTS)} PASS" + (f", 실패: {failed}" if failed else ""))


if __name__ == "__main__":
    main()
