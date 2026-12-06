"""User settings: UI settings, current caption style, saved caption styles, UI themes (unlimited)."""

from typing import Annotated

from fastapi import APIRouter, Path, Response, status

from app.api.deps import CurrentUser, UserDb
from app.core.errors import ErrorResponse
from app.schemas.settings import SavedStyleIn, SavedStyleOut, SettingsOut, SettingsUpdate, ThemeIn, ThemeOut
from app.services import settings as service

router = APIRouter(
    prefix="/settings",
    tags=["settings"],
    responses={401: {"model": ErrorResponse}, 404: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
LocalId = Annotated[str, Path(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9._:-]+$")]


@router.get("", response_model=SettingsOut, summary="내 설정")
def get_settings(user: CurrentUser, db: UserDb) -> SettingsOut:
    return service.get_settings(db, user)


@router.patch(
    "",
    response_model=SettingsOut,
    summary="설정 수정",
    description="처음 저장할 때는 `base_revision: 0`. revision이 다르면 409.",
    responses={409: {"model": ErrorResponse}},
)
def update_settings(body: SettingsUpdate, user: CurrentUser, db: UserDb) -> SettingsOut:
    return service.update_settings(db, user, body)


@router.put("/caption-styles/{local_id}", response_model=SavedStyleOut, summary="자막 스타일 저장(생성·수정)")
def put_style(local_id: LocalId, body: SavedStyleIn, user: CurrentUser, db: UserDb) -> SavedStyleOut:
    return service.put_style(db, user, local_id, body)


@router.delete("/caption-styles/{local_id}", status_code=status.HTTP_204_NO_CONTENT, summary="자막 스타일 삭제")
def delete_style(local_id: LocalId, user: CurrentUser, db: UserDb) -> Response:
    service.delete_style(db, user, local_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/themes/{local_id}", response_model=ThemeOut, summary="UI 테마 저장(생성·수정)")
def put_theme(local_id: LocalId, body: ThemeIn, user: CurrentUser, db: UserDb) -> ThemeOut:
    return service.put_theme(db, user, local_id, body)


@router.delete("/themes/{local_id}", status_code=status.HTTP_204_NO_CONTENT, summary="UI 테마 삭제")
def delete_theme(local_id: LocalId, user: CurrentUser, db: UserDb) -> Response:
    service.delete_theme(db, user, local_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
