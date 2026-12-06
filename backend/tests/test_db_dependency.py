"""Regression: request DB sessions must commit before the response is sent.

With FastAPI's default yield-dependency scope ("request") the commit ran after the client already had
the response, so a fast follow-up request (e.g. right after login) could miss the new session row and
get 401 session_revoked. TestClient waits for the whole cycle, so the scope itself is pinned here; the
race was reproduced and re-checked over real HTTP (docs/AI_SYSTEM.md, STEP 02 report).
"""

from typing import get_args

from app.api.deps import Db, UserDb


def test_db_dependencies_commit_before_response() -> None:
    for alias in (Db, UserDb):
        depends = get_args(alias)[1]
        assert depends.scope == "function"
