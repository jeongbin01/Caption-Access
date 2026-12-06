"""FastAPI entry point: `uvicorn app.main:app`."""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app import __version__
from app.api.v1.router import api_router
from app.core.config import Settings, get_settings
from app.core.cookies import CSRF_HEADER, OriginCheckMiddleware
from app.core.errors import register_error_handlers
from app.core.logging import configure_logging
from app.core.middleware import RequestIdMiddleware
from app.core.request_context import REQUEST_ID_HEADER


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    configure_logging(settings.log_level)

    app = FastAPI(
        title="Caption Access API",
        version=__version__,
        description="AI 기반 CC 자막 접근성 플랫폼 API. 시간 값은 모두 초(second) 단위입니다.",
        openapi_url="/api/v1/openapi.json" if settings.docs_enabled else None,
        docs_url="/api/docs" if settings.docs_enabled else None,
        redoc_url=None,
    )
    app.state.settings = settings

    # Order: CORS is outermost so even error responses carry CORS headers; request ID wraps the app.
    app.add_middleware(OriginCheckMiddleware, allowed_origins=settings.cors_origins)
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", CSRF_HEADER, REQUEST_ID_HEADER],
        expose_headers=[REQUEST_ID_HEADER],
        max_age=600,
    )

    register_error_handlers(app)
    app.include_router(api_router)
    return app


app = create_app()
