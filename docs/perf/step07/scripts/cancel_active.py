"""Cancels the TEST DB's queued/processing jobs through the API (as their test owner)."""
from sqlalchemy import text

from tests.e2e_ai import Session
from tests.perf_ai import _engine

with _engine().connect() as c:
    rows = c.execute(text("select j.id, u.email from public.ai_jobs j join public.users u on u.id = j.owner_id "
                          "where j.status in ('queued', 'processing')")).all()
for jid, email in rows:
    s = Session("http://127.0.0.1:8001", email)
    r = s.c.post(f"/api/v1/ai/jobs/{jid}/cancel", headers=s.h)
    print("cancel", str(jid)[:8], r.status_code)
