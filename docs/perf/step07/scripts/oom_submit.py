import sys, time
from pathlib import Path
from tests.e2e_ai import Session, make_user
from tests.perf_ai import _engine, submit, _job, _wait_progress, _usage_rows, _result_rows
e = _engine()
if sys.argv[1] == "submit":
    email = make_user(e, "fault")[1]; s = Session("http://127.0.0.1:8001", email)
    j = submit(s, Path("/perf/media/m0060.m4a"), "auto")["job_id"]
    Path("/perf/oom.job").write_text(f"{j} {email}")
    print("job", j[:8], "progress at kill point:", _wait_progress(s, j, float(sys.argv[2]), 900)["progress"])
else:
    j, email = Path("/perf/oom.job").read_text().split()
    s = Session("http://127.0.0.1:8001", email)
    end = time.monotonic() + float(sys.argv[2])
    while True:
        job = _job(s, j)
        if sys.argv[1] == "show" or job["status"] in ("needs-review", "failed", "canceled") or time.monotonic() > end: break
        time.sleep(3)
    print(f"status={job['status']} code={job['error_code']} attempts={job['attempts']} progress={job['progress']} usage={_usage_rows(e, j)} results={_result_rows(e, j)}")
