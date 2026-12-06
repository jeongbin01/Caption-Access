"""Common API error format.

Every error response has the same shape:

    {"error": {"code": "not_found", "message": "...", "request_id": "...", "details": [...]}}

Messages are short Korean sentences safe to show to users. Internal exceptions are
logged with the request ID but never returned to the client.
"""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.request_context import get_request_id


class ErrorDetail(BaseModel):
    code: str
    message: str
    request_id: str | None
    details: list[dict[str, Any]] | None = None


class ErrorResponse(BaseModel):
    """Body of every error response (documented in OpenAPI)."""

    error: ErrorDetail


class AppError(Exception):
    """Raise from services to return a specific status and code."""

    def __init__(
        self,
        status_code: int,
        code: str,
        message: str,
        details: list[dict[str, Any]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details
        self.headers = headers


class NotFoundError(AppError):
    def __init__(self, message: str = "요청한 항목을 찾을 수 없어요.") -> None:
        super().__init__(404, "not_found", message)


class UnauthorizedError(AppError):
    def __init__(self, message: str = "로그인이 필요해요.") -> None:
        super().__init__(401, "unauthorized", message)


class ForbiddenError(AppError):
    def __init__(self, message: str = "이 작업을 할 권한이 없어요.") -> None:
        super().__init__(403, "forbidden", message)


class ConflictError(AppError):
    def __init__(self, message: str = "다른 곳에서 먼저 수정되었어요.") -> None:
        super().__init__(409, "conflict", message)


_STATUS_CODES: dict[int, tuple[str, str]] = {
    400: ("bad_request", "요청 형식이 올바르지 않아요."),
    401: ("unauthorized", "로그인이 필요해요."),
    403: ("forbidden", "이 작업을 할 권한이 없어요."),
    404: ("not_found", "요청한 항목을 찾을 수 없어요."),
    405: ("method_not_allowed", "지원하지 않는 요청 방식이에요."),
    409: ("conflict", "다른 곳에서 먼저 수정되었어요."),
    413: ("payload_too_large", "요청이 너무 커요."),
    429: ("rate_limited", "요청이 너무 많아요. 잠시 후 다시 시도해 주세요."),
    503: ("service_unavailable", "서비스를 일시적으로 사용할 수 없어요."),
}


def error_body(code: str, message: str, details: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    body: dict[str, Any] = {"code": code, "message": message, "request_id": get_request_id()}
    if details:
        body["details"] = details
    return {"error": body}


async def _app_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, AppError)
    return JSONResponse(
        error_body(exc.code, exc.message, exc.details), status_code=exc.status_code, headers=exc.headers
    )


async def _http_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, StarletteHTTPException)
    code, default_message = _STATUS_CODES.get(exc.status_code, ("http_error", "요청을 처리하지 못했어요."))
    # Framework-raised HTTP errors carry English internals ("There was an error parsing the body").
    # Our own errors use AppError, so always show the fixed Korean message here.
    message = default_message
    return JSONResponse(error_body(code, message), status_code=exc.status_code, headers=getattr(exc, "headers", None))


async def _validation_error(_: Request, exc: Exception) -> JSONResponse:
    assert isinstance(exc, RequestValidationError)
    # Input values are omitted on purpose: they may contain personal data.
    details = [
        {"loc": [str(part) for part in err.get("loc", ())], "type": err.get("type"), "message": err.get("msg")}
        for err in exc.errors()
    ]
    return JSONResponse(error_body("validation_error", "입력값을 확인해 주세요.", details), status_code=422)


INTERNAL_ERROR_MESSAGE = "일시적인 오류가 발생했어요. 잠시 후 다시 시도해 주세요."


def register_error_handlers(app: FastAPI) -> None:
    """Unhandled exceptions are turned into 500s by `RequestIdMiddleware`."""
    app.add_exception_handler(AppError, _app_error)
    app.add_exception_handler(StarletteHTTPException, _http_error)
    app.add_exception_handler(RequestValidationError, _validation_error)
