from fastapi.testclient import TestClient


def _assert_error_shape(body: dict, code: str) -> dict:
    assert set(body) == {"error"}
    error = body["error"]
    assert error["code"] == code
    assert isinstance(error["message"], str) and error["message"]
    assert isinstance(error["request_id"], str) and error["request_id"]
    return error


def test_unknown_route_uses_common_error(client: TestClient) -> None:
    res = client.get("/api/v1/does-not-exist")
    assert res.status_code == 404
    error = _assert_error_shape(res.json(), "not_found")
    assert error["message"] == "요청한 항목을 찾을 수 없어요."
    assert error["request_id"] == res.headers["x-request-id"]


def test_method_not_allowed(client: TestClient) -> None:
    res = client.delete("/api/v1/health")
    assert res.status_code == 405
    _assert_error_shape(res.json(), "method_not_allowed")


def test_app_error_message_passes_through(client: TestClient) -> None:
    res = client.get("/__test__/missing")
    assert res.status_code == 404
    assert _assert_error_shape(res.json(), "not_found")["message"] == "프로젝트를 찾을 수 없어요."


def test_validation_error_lists_fields_without_echoing_input(client: TestClient) -> None:
    res = client.post("/__test__/echo", json={"title": "private-value-123"})
    assert res.status_code == 422
    error = _assert_error_shape(res.json(), "validation_error")
    assert error["details"][0]["loc"] == ["body", "title"]
    assert "private-value-123" not in res.text


def test_malformed_json_is_validation_error(client: TestClient) -> None:
    res = client.post("/__test__/echo", content=b"{not json", headers={"content-type": "application/json"})
    assert res.status_code == 422
    _assert_error_shape(res.json(), "validation_error")


def test_unhandled_exception_hides_details_and_keeps_request_id(client: TestClient) -> None:
    res = client.get("/__test__/boom", headers={"X-Request-ID": "trace-abc-123"})
    assert res.status_code == 500
    error = _assert_error_shape(res.json(), "internal_error")
    assert error["request_id"] == "trace-abc-123"
    assert res.headers["x-request-id"] == "trace-abc-123"
    assert "secret internal detail" not in res.text


def test_framework_http_errors_never_leak_english_details(client: TestClient) -> None:
    res = client.post("/__test__/echo", content=b"\xff\xfe", headers={"content-type": "application/json"})
    assert res.status_code in (400, 422)
    assert "There was an error" not in res.text
