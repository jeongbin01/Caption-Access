"""All /api/v1 routes. Feature routers are added here as each STEP lands."""

from fastapi import APIRouter

from app.api.v1 import ai, auth, health, me, media, projects, settings

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.router)
api_router.include_router(auth.router)
api_router.include_router(me.router)
api_router.include_router(projects.router)
api_router.include_router(media.router)
api_router.include_router(settings.router)
api_router.include_router(ai.router)
