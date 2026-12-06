"""Real broker: a job legitimately waiting behind another is NOT resent by recover_stale."""
import subprocess, time
from pathlib import Path
from tests.e2e_ai import Session, make_user
from tests.perf_ai import _engine, submit, collect, _job, _usage_rows, _result_rows, _wait_progress
from sqlalchemy import text
e = _engine()
with e.connect() as c:
    print("lost job 98c29468:", c.execute(text("select status, attempts, billed_seconds from public.ai_jobs where id::text like '98c29468%'")).all(),
          _usage_rows(e, c.execute(text("select id::text from public.ai_jobs where id::text like '98c29468%'")).scalar()))
a = Session("http://127.0.0.1:8001", make_user(e, "fault")[1]); b = Session("http://127.0.0.1:8001", make_user(e, "fault")[1])
run = submit(a, Path("/perf/media/m0300.m4a"), "auto")["job_id"]
_wait_progress(a, run, 0.05)
wait = submit(b, Path("/perf/media/m0010.m4a"), "auto")["job_id"]
print("waiting job:", _job(b, wait)["status"]); time.sleep(70)
Path("/perf/flags/recover-now.request").write_text("x")
while not Path("/perf/flags/recover-now.out").exists(): time.sleep(1)
print("recover:", Path("/perf/flags/recover-now.out").read_text().strip().splitlines()[-1])
for s, j, f in ((a, run, "m0300"), (b, wait, "m0010")):
    collect(s, {"file": f, "job_id": j, "requested_at": time.time()}, 900)
    jj = _job(s, j); print(f, jj["status"], "attempts", jj["attempts"], "usage", _usage_rows(e, j), "results", _result_rows(e, j))
