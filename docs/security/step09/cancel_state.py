"""취소 점검 보조(읽기 전용 + 테스트 계정 정리): 테스트 DB에서 cancel probe 계정의 작업·결과·사용량을 출력합니다.
    python cancel_state.py [cleanup]   (ca-pw 안, DATABASE_URL을 테스트 DB로 바꾼 뒤)"""
import sys

from sqlalchemy import create_engine, text

from app.core.config import get_settings

url = get_settings().database_url.get_secret_value()
if not url.endswith("_test"):
    raise SystemExit("refusing: not the test database")
e = create_engine(url)
P = {"p": "e2e-ai-pw-s09cancel%"}
with e.connect() as c:
    for r in c.execute(text(
        "select u.email, j.id, j.status, j.progress, j.features, "
        "(select count(*) from public.ai_job_results x where x.job_id = j.id) results "
        "from public.users u left join public.ai_jobs j on j.owner_id = u.id where u.email like :p order by j.created_at"), P):
        print("job", r.email[:24], str(r.id)[:8], r.status, r.progress, r.features, "results=", r.results)
    for r in c.execute(text(
        "select r.job_id, r.feature, r.status, r.quantity_seconds from public.usage_records r "
        "join public.users u on u.id = r.owner_id where u.email like :p"), P):
        print("usage", str(r.job_id)[:8], r.feature, r.status, r.quantity_seconds)
    print("active jobs in test DB:", c.execute(text(
        "select count(*) from public.ai_jobs where status in ('queued','processing')")).scalar())
if sys.argv[1:] == ["cleanup"]:
    with e.begin() as c:
        print("deleted users:", c.execute(text("delete from public.users where email like :p"), P).rowcount)
