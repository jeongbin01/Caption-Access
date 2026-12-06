"""Media files: upload, signed download, deletion and retention purge.

- Rows live in media_assets (users can only read their own via RLS; the API writes them).
- Object keys are `<owner id>/<media id>.<ext>`: server-generated, unique, no user input.
- Uploading audio/video for AI needs the matching consent (ai_audio_upload / ai_video_upload).
- Download links are time-limited: S3 presigned URLs, or for local storage an API URL signed
  with HMAC over (media id, expiry).
"""

import base64
import hashlib
import hmac
import logging
import time
import uuid
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from sqlalchemy import exists, func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError, NotFoundError
from app.core.security import AuthNotConfiguredError, same_token
from app.models import AiJob, MediaAsset, Project
from app.models.ai import ACTIVE_JOB_STATUSES
from app.repositories import account as account_repo
from app.services.file_types import (
    SNIFF_BYTES,
    FileType,
    FileTypeError,
    check_content,
    resolve_type,
    safe_display_name,
)
from app.storage import Storage, StorageError

logger = logging.getLogger("app.media")

CONSENT_FOR = {"audio": "ai_audio_upload", "video": "ai_video_upload"}


class UnsupportedMediaError(AppError):
    def __init__(self) -> None:
        super().__init__(
            415,
            "unsupported_media_type",
            "지원하지 않는 파일 형식이에요. MP3·WAV·M4A·AAC·OGG·FLAC·WebM 오디오나 MP4·MOV·WebM 영상을 올려 주세요.",
        )


class TooLargeError(AppError):
    def __init__(self, max_mb: int) -> None:
        super().__init__(413, "payload_too_large", f"파일이 너무 커요. {max_mb}MB 이하로 올려 주세요.")


class StorageUnavailableError(AppError):
    def __init__(self) -> None:
        super().__init__(503, "storage_unavailable", "파일 저장소에 연결할 수 없어요. 잠시 후 다시 시도해 주세요.")


def _now() -> datetime:
    return datetime.now(UTC)


# --- upload ---
@dataclass(frozen=True)
class UploadPlan:
    media_id: uuid.UUID
    owner_id: uuid.UUID
    project_id: uuid.UUID
    consent_record_id: uuid.UUID
    file_type: FileType
    display_name: str

    @property
    def key(self) -> str:
        return f"{self.owner_id}/{self.media_id}.{self.file_type.ext}"


def plan_upload(
    user_db: Session,
    settings: Settings,
    owner_id: uuid.UUID,
    project_id: uuid.UUID,
    kind: str,
    filename: str,
    declared_mime: str,
) -> UploadPlan:
    """Checks ownership, consent and the claimed type before reading the body."""
    project = user_db.execute(
        select(Project.id).where(Project.id == project_id, Project.owner_id == owner_id)
    ).scalar_one_or_none()
    if project is None:
        raise NotFoundError("프로젝트를 찾을 수 없어요.")
    consent = account_repo.latest_consents(user_db, owner_id).get(CONSENT_FOR[kind])
    if consent is None or not consent.granted:
        raise AppError(403, "consent_required", "파일을 올리려면 먼저 업로드 동의가 필요해요.")
    if consent.document_version != settings.upload_consent_version:
        raise AppError(403, "consent_outdated", "업로드 안내가 바뀌었어요. 내용을 확인하고 다시 동의해 주세요.")
    try:
        file_type = resolve_type(kind, filename, declared_mime)
    except FileTypeError as exc:
        raise UnsupportedMediaError() from exc
    return UploadPlan(uuid.uuid4(), owner_id, project_id, consent.id, file_type, safe_display_name(filename))


@dataclass(frozen=True)
class Received:
    path: Path
    size: int
    sha256: str


async def receive_to_temp(chunks: AsyncIterator[bytes], tmp_dir: Path, plan: UploadPlan, max_bytes: int) -> Received:
    """Streams the body to a temp file, enforcing the size limit and checking the leading bytes."""
    tmp_dir.mkdir(parents=True, exist_ok=True)
    path = tmp_dir / f"{plan.media_id}.upload"
    digest = hashlib.sha256()
    size = 0
    head = b""
    try:
        with path.open("xb") as out:
            async for chunk in chunks:
                if not chunk:
                    continue
                size += len(chunk)
                if size > max_bytes:
                    raise TooLargeError(max_bytes // (1024 * 1024))
                if len(head) < SNIFF_BYTES:
                    head += chunk[: SNIFF_BYTES - len(head)]
                digest.update(chunk)
                out.write(chunk)
        if size == 0:
            raise AppError(422, "empty_file", "빈 파일은 올릴 수 없어요.")
        try:
            check_content(plan.file_type, head)
        except FileTypeError as exc:
            raise UnsupportedMediaError() from exc
        return Received(path, size, digest.hexdigest())
    except BaseException:
        path.unlink(missing_ok=True)
        raise


def store_upload(db: Session, storage: Storage, settings: Settings, plan: UploadPlan, got: Received) -> MediaAsset:
    try:
        storage.put_file(plan.key, got.path, plan.file_type.mime)
    except StorageError as exc:
        logger.error("Storage write failed: %s", exc)
        raise StorageUnavailableError() from exc
    row = MediaAsset(
        id=plan.media_id,
        owner_id=plan.owner_id,
        project_id=plan.project_id,
        consent_record_id=plan.consent_record_id,
        kind=plan.file_type.kind,
        status="verified",
        storage_bucket=storage.bucket,
        storage_path=plan.key,
        original_filename=plan.display_name,
        mime_type=plan.file_type.mime,
        size_bytes=got.size,
        sha256=got.sha256,
        expires_at=_now() + timedelta(days=settings.media_retention_days),
    )
    try:
        db.add(row)
        db.flush()
        db.refresh(row)
    except Exception:
        storage.delete(plan.key)  # don't leave an orphaned object behind
        raise
    logger.info("Media stored id=%s kind=%s size=%d", row.id, row.kind, row.size_bytes)
    return row


# --- read ---
def list_media(user_db: Session, owner_id: uuid.UUID, project_id: uuid.UUID) -> list[MediaAsset]:
    return list(
        user_db.execute(
            select(MediaAsset)
            .where(
                MediaAsset.owner_id == owner_id,
                MediaAsset.project_id == project_id,
                MediaAsset.deleted_at.is_(None),
            )
            .order_by(MediaAsset.created_at.desc())
        ).scalars()
    )


def get_media(user_db: Session, owner_id: uuid.UUID, media_id: uuid.UUID) -> MediaAsset:
    row = user_db.execute(
        select(MediaAsset).where(
            MediaAsset.id == media_id, MediaAsset.owner_id == owner_id, MediaAsset.deleted_at.is_(None)
        )
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("파일을 찾을 수 없어요.")
    return row


# --- signed local download URLs ---
def _signing_key(settings: Settings) -> bytes:
    if settings.jwt_secret_key is None:
        raise AuthNotConfiguredError()
    return hmac.new(settings.jwt_secret_key.get_secret_value().encode(), b"media-download", hashlib.sha256).digest()


def sign_download(settings: Settings, media_id: uuid.UUID, expires: int) -> str:
    mac = hmac.new(_signing_key(settings), f"{media_id}:{expires}".encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(mac).rstrip(b"=").decode()


def check_download_signature(settings: Settings, media_id: uuid.UUID, expires: int, signature: str) -> None:
    if expires < int(time.time()) or not same_token(signature, sign_download(settings, media_id, expires)):
        raise AppError(403, "link_expired", "다운로드 링크가 만료되었어요. 다시 열어 주세요.")


def download_url(settings: Settings, storage: Storage, row: MediaAsset, api_base: str) -> str:
    expires_in = settings.download_url_expire_seconds
    try:
        direct = storage.presigned_url(row.storage_path, expires_in, row.original_filename, row.mime_type)
    except StorageError as exc:
        raise StorageUnavailableError() from exc
    if direct:
        return direct
    expires = int(time.time()) + expires_in
    return (
        f"{api_base}/api/v1/media/{row.id}/file?expires={expires}&signature={sign_download(settings, row.id, expires)}"
    )


def live_media(db: Session, media_id: uuid.UUID) -> MediaAsset:
    row = db.execute(
        select(MediaAsset).where(MediaAsset.id == media_id, MediaAsset.deleted_at.is_(None))
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("파일을 찾을 수 없어요.")
    return row


# --- deletion ---
def _in_ai_use():
    """True for a media row an AI job is still working on (it must not disappear mid-job)."""
    return exists().where(AiJob.media_asset_id == MediaAsset.id, AiJob.status.in_(ACTIVE_JOB_STATUSES))


class MediaInUseError(AppError):
    def __init__(self) -> None:
        super().__init__(
            409, "media_in_use", "AI 작업이 진행 중인 파일이에요. 작업을 취소하거나 끝난 뒤 삭제해 주세요."
        )


def mark_deleted(db: Session, owner_id: uuid.UUID, media_id: uuid.UUID) -> str:
    row = db.execute(
        select(MediaAsset)
        .where(MediaAsset.id == media_id, MediaAsset.owner_id == owner_id, MediaAsset.deleted_at.is_(None))
        .with_for_update()
    ).scalar_one_or_none()
    if row is None:
        raise NotFoundError("파일을 찾을 수 없어요.")
    if db.execute(select(_in_ai_use().where(MediaAsset.id == media_id))).scalar():
        raise MediaInUseError()
    row.status = "deleted"
    row.deleted_at = _now()
    return row.storage_path


def live_keys_of_owner(db: Session, owner_id: uuid.UUID) -> list[str]:
    return list(
        db.execute(
            select(MediaAsset.storage_path).where(MediaAsset.owner_id == owner_id, MediaAsset.deleted_at.is_(None))
        ).scalars()
    )


def remove_objects(storage: Storage, keys: list[str]) -> int:
    """Deletes stored objects after their rows are gone; failures are logged for the purge job."""
    removed = 0
    for key in keys:
        try:
            storage.delete(key)
            removed += 1
        except StorageError as exc:
            logger.error("Storage delete failed (will be retried by purge): %s", exc)
    return removed


@dataclass(frozen=True)
class PurgeResult:
    purged: int  # files deleted and rows marked deleted
    failed: int  # storage errors; retried on the next run
    protected: int  # expired but an AI job is still using them; purged after the job ends


def purge_expired(db: Session, storage: Storage, now: datetime | None = None, batch_size: int = 500) -> PurgeResult:
    """Retention: deletes one batch of files past expires_at and marks their rows deleted.

    Rows are locked with SKIP LOCKED, so two purges running at once never touch the same file.
    Files an active AI job points at are left alone until the job finishes.
    """
    now = now or _now()
    expired = (MediaAsset.deleted_at.is_(None), MediaAsset.expires_at <= now)
    rows = (
        db.execute(
            select(MediaAsset)
            .where(*expired, ~_in_ai_use())
            .order_by(MediaAsset.expires_at)
            .with_for_update(of=MediaAsset, skip_locked=True)
            .limit(batch_size)
        )
        .scalars()
        .all()
    )
    purged = failed = 0
    for row in rows:
        try:
            storage.delete(row.storage_path)
        except StorageError as exc:
            failed += 1
            logger.error("Purge failed for media id=%s: %s", row.id, exc)
            continue
        row.status = "deleted"
        row.deleted_at = now
        purged += 1
    protected = db.execute(select(func.count()).select_from(MediaAsset).where(*expired, _in_ai_use())).scalar_one()
    if protected:
        logger.info("Purge kept %d expired media file(s) still used by AI jobs", protected)
    logger.info("Purged %d expired media file(s), %d failed", purged, failed)
    return PurgeResult(purged, failed, protected)
