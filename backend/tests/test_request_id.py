import re

import pytest
from fastapi.testclient import TestClient

from app.core.request_context import resolve_request_id


def test_generates_request_id(client: TestClient) -> None:
    res = client.get("/api/v1/health")
    assert re.fullmatch(r"[0-9a-f]{32}", res.headers["x-request-id"])


def test_each_request_gets_a_new_id(client: TestClient) -> None:
    first = client.get("/api/v1/health").headers["x-request-id"]
    second = client.get("/api/v1/health").headers["x-request-id"]
    assert first != second


def test_echoes_valid_incoming_id(client: TestClient) -> None:
    res = client.get("/api/v1/health", headers={"X-Request-ID": "frontend-req-0001"})
    assert res.headers["x-request-id"] == "frontend-req-0001"


UNSAFE_IDS = ["short", "a" * 65, "has space inside", "line\nbreak-inject", "<script>alert(1)</script>"]


@pytest.mark.parametrize("bad", UNSAFE_IDS)
def test_rejects_unsafe_incoming_id(bad: str) -> None:
    resolved = resolve_request_id(bad)
    assert resolved != bad
    assert re.fullmatch(r"[0-9a-f]{32}", resolved)
