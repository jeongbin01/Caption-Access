"""The signed-in user's own account."""

from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Header, Response, status

from app.api.deps import CurrentUser, Db, MailerDep, SettingsDep, UserDb
from app.api.v1.media import StorageDep
from app.core.cookies import clear_auth_cookies
from app.core.errors import ErrorResponse
from app.schemas.account import AccountDeleteRequest, ConsentCreate, ConsentRecordOut, MeResponse, MeUpdate
from app.services import account as service
from app.services import auth as auth_service
from app.services import mail_delivery
from app.services import media as media_service

router = APIRouter(
    prefix="/me",
    tags=["me"],
    responses={401: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)


@router.get("", response_model=MeResponse, summary="내 계정")
def get_me(user: CurrentUser, db: UserDb, settings: SettingsDep) -> MeResponse:
    return service.get_me(db, user, settings)


@router.patch("", response_model=MeResponse, summary="프로필 수정", responses={422: {"model": ErrorResponse}})
def update_me(body: MeUpdate, user: CurrentUser, db: UserDb, settings: SettingsDep) -> MeResponse:
    return service.update_me(db, user, body, settings)


@router.delete(
    "",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="계정 삭제",
    description="계정을 삭제하고, 프로필·프로젝트·자막 등 모든 데이터가 함께 삭제됩니다. 이메일과 비밀번호로 한 번 더 확인합니다.",
    responses={400: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def delete_me(
    body: AccountDeleteRequest,
    user: CurrentUser,
    db: Db,
    settings: SettingsDep,
    storage: StorageDep,
    tasks: BackgroundTasks,
    mailer: MailerDep,
) -> Response:
    keys = media_service.live_keys_of_owner(db, user.id)
    farewell = auth_service.delete_account(db, user.id, body.confirm_email, body.password)
    db.commit()  # rows are gone first; then the uploaded files
    tasks.add_task(media_service.remove_objects, storage, keys)
    if farewell is not None:
        tasks.add_task(mail_delivery.dispatch, farewell, mailer, settings)
    out = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_auth_cookies(out, settings)
    return out


@router.get("/consents", response_model=list[ConsentRecordOut], summary="동의 기록")
def list_consents(user: CurrentUser, db: UserDb) -> list[ConsentRecordOut]:
    return service.list_consents(db, user)


@router.post(
    "/consents",
    response_model=ConsentRecordOut,
    status_code=status.HTTP_201_CREATED,
    summary="동의 기록 추가",
    responses={409: {"model": ErrorResponse}, 422: {"model": ErrorResponse}},
)
def add_consent(
    body: ConsentCreate,
    user: CurrentUser,
    db: UserDb,
    settings: SettingsDep,
    user_agent: Annotated[str | None, Header()] = None,
) -> ConsentRecordOut:
    return service.record_consent(db, user, body, settings, user_agent)
