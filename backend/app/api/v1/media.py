"""Media upload / download / delete. Bytes are streamed; nothing is buffered whole in memory."""

import tempfile
import uuid
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, Header, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse

from app.api.deps import CurrentUser, Db, SettingsDep, UserDb
from app.core.errors import AppError, ErrorResponse
from app.schemas.media import DownloadUrl, MediaList, MediaOut
from app.services import media as service
from app.storage import LocalStorage, Storage, build_storage

router = APIRouter(
    tags=["media"],
    responses={401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}, 404: {"model": ErrorResponse}},
)

_storages: dict[int, Storage] = {}


def get_storage(settings: SettingsDep) -> Storage:
    """One storage client per app settings object."""
    key = id(settings)
    if key not in _storages:
        _storages[key] = build_storage(settings)
    return _storages[key]


StorageDep = Annotated[Storage, Depends(get_storage)]


def _tmp_dir(storage: Storage) -> Path:
    if isinstance(storage, LocalStorage):
        return storage.tmp_dir()  # same filesystem as the target: the final move is atomic
    return Path(tempfile.gettempdir()) / "caption-access-uploads"


@router.post(
    "/projects/{project_id}/media",
    response_model=MediaOut,
    status_code=status.HTTP_201_CREATED,
    summary="미디어 업로드",
    description=(
        "요청 본문에 파일 바이트를 그대로 보냅니다(multipart 아님). `Content-Type`은 파일의 MIME 형식입니다. "
        "확장자·MIME·실제 파일 내용이 모두 맞아야 하고, 해당 업로드 동의(ai_audio_upload / ai_video_upload)가 필요합니다."
    ),
    responses={413: {"model": ErrorResponse}, 415: {"model": ErrorResponse}, 503: {"model": ErrorResponse}},
)
async def upload_media(
    project_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    user_db: UserDb,
    db: Db,
    settings: SettingsDep,
    storage: StorageDep,
    kind: Annotated[Literal["audio", "video"], Query()],
    filename: Annotated[str, Query(min_length=1, max_length=255)],
    content_type: Annotated[str, Header()] = "",
    content_length: Annotated[int | None, Header()] = None,
) -> MediaOut:
    if content_length is not None and content_length > settings.max_upload_bytes:
        raise service.TooLargeError(settings.max_upload_mb)  # before reading a single byte
    plan = await run_in_threadpool(
        service.plan_upload, user_db, settings, user.id, project_id, kind, filename, content_type
    )
    received = await service.receive_to_temp(request.stream(), _tmp_dir(storage), plan, settings.max_upload_bytes)
    try:
        row = await run_in_threadpool(service.store_upload, db, storage, settings, plan, received)
        await run_in_threadpool(db.commit)
    finally:
        received.path.unlink(missing_ok=True)
    return MediaOut.model_validate(row)


@router.get("/projects/{project_id}/media", response_model=MediaList, summary="프로젝트의 미디어 목록")
def list_media(project_id: uuid.UUID, user: CurrentUser, user_db: UserDb) -> MediaList:
    rows = service.list_media(user_db, user.id, project_id)
    return MediaList(items=[MediaOut.model_validate(r) for r in rows])


@router.get("/media/{media_id}", response_model=MediaOut, summary="미디어 정보")
def get_media(media_id: uuid.UUID, user: CurrentUser, user_db: UserDb) -> MediaOut:
    return MediaOut.model_validate(service.get_media(user_db, user.id, media_id))


@router.get("/media/{media_id}/download-url", response_model=DownloadUrl, summary="만료되는 다운로드 링크")
def get_download_url(
    media_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    user_db: UserDb,
    settings: SettingsDep,
    storage: StorageDep,
) -> DownloadUrl:
    row = service.get_media(user_db, user.id, media_id)
    api_base = str(request.base_url).rstrip("/")
    url = service.download_url(settings, storage, row, api_base)
    return DownloadUrl(url=url, expires_in=settings.download_url_expire_seconds)


@router.get(
    "/media/{media_id}/file",
    summary="서명된 링크로 파일 받기 (로컬 저장소)",
    description="`download-url`이 준 링크로만 열 수 있습니다. Range 요청(영상 탐색)을 지원합니다.",
    response_class=FileResponse,
)
def serve_file(
    media_id: uuid.UUID,
    db: Db,
    settings: SettingsDep,
    storage: StorageDep,
    expires: Annotated[int, Query()],
    signature: Annotated[str, Query(min_length=20, max_length=64)],
) -> FileResponse:
    service.check_download_signature(settings, media_id, expires, signature)
    row = service.live_media(db, media_id)
    path = storage.local_path(row.storage_path)
    if path is None or not path.is_file():
        raise AppError(404, "not_found", "파일을 찾을 수 없어요.")
    return FileResponse(
        path,
        media_type=row.mime_type,
        filename=row.original_filename or f"media.{row.storage_path.rsplit('.', 1)[-1]}",
        content_disposition_type="inline",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cache-Control": "private, max-age=60",
            "Referrer-Policy": "no-referrer",
        },
    )


@router.delete("/media/{media_id}", status_code=status.HTTP_204_NO_CONTENT, summary="미디어 삭제")
def delete_media(
    media_id: uuid.UUID, user: CurrentUser, db: Db, storage: StorageDep, tasks: BackgroundTasks
) -> Response:
    key = service.mark_deleted(db, user.id, media_id)
    db.commit()  # the row is gone for the user before the object is removed
    tasks.add_task(service.remove_objects, storage, [key])
    return Response(status_code=status.HTTP_204_NO_CONTENT)
