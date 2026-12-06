"""Test accounts for the browser E2E, in the TEST database only (run inside the E2E container).

    python /e2e/users.py create 3     -> JSON list of {"id", "email"} (password: tests.e2e_ai.PASSWORD)
    python /e2e/users.py cleanup      -> deletes every account this script created (and their data)
    python /e2e/users.py quota <user id>  -> a settled usage row that fills the E2E monthly limit
"""

import json
import sys

from sqlalchemy import create_engine, text

from app.core.config import get_settings
from tests.e2e_ai import make_user

PREFIX = "e2e-ai-pw-"


def main() -> None:
    url = get_settings().database_url.get_secret_value()
    if not url.endswith("_test"):
        raise SystemExit("refusing: not the test database")
    engine = create_engine(url)
    cmd = sys.argv[1]
    if cmd == "create":
        users = [make_user(engine, "pw") for _ in range(int(sys.argv[2]))]
        print(json.dumps([{"id": str(uid), "email": email} for uid, email in users]))
    elif cmd == "cleanup":
        with engine.begin() as c:
            n = c.execute(text("delete from public.users where email like :p"), {"p": PREFIX + "%"}).rowcount
        print(json.dumps({"deleted": n}))
    elif cmd == "quota":
        # Test fixture only: one settled row as large as the E2E container's monthly limit.
        with engine.begin() as c:
            c.execute(text(
                "insert into public.usage_records (owner_id, job_id, feature, quantity_seconds, status, period_month, settled_at) "
                "values (:u, null, 'transcription', :q, 'settled', date_trunc('month', now())::date, now())"
            ), {"u": sys.argv[2], "q": int(get_settings().ai_monthly_limit_seconds or 0)})
        print(json.dumps({"filled": sys.argv[2]}))
    else:
        raise SystemExit(f"unknown command {cmd}")


if __name__ == "__main__":
    main()
