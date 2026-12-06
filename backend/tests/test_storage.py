"""Storage providers, file-type checks and signed download links (no database)."""

import time
import uuid
from pathlib import Path

import pytest

from app.core.config import Settings
from app.core.errors import AppError
from app.services import media as media_service
from app.services.file_types import FileTypeError, check_content, resolve_type, safe_display_name
from app.storage import LocalStorage, StorageError, build_storage, validate_key
from app.storage.s3 import S3Storage
from tests.auth_helpers import TEST_JWT_SECRET

MP3 = b"ID3\x04\x00\x00\x00\x00\x00\x00" + b"\x00" * 60
WAV = b"RIFF\x24\x00\x00\x00WAVEfmt " + b"\x00" * 50
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 50
WEBM = b"\x1a\x45\xdf\xa3" + b"\x00" * 60
HTML = b"<!doctype html><script>alert(1)</script>" + b" " * 30


# --- file types ---
@pytest.mark.parametrize(
    ("kind", "name", "mime", "head"),
    [
        ("audio", "voice.mp3", "audio/mpeg", MP3),
        ("audio", "VOICE.WAV", "audio/x-wav", WAV),
        ("audio", "a.m4a", "audio/mp4", MP4),
        ("video", "clip.mp4", "video/mp4", MP4),
        ("video", "clip.webm", "video/webm; codecs=vp9", WEBM),
    ],
)
def test_accepts_matching_files(kind: str, name: str, mime: str, head: bytes) -> None:
    check_content(resolve_type(kind, name, mime), head)


@pytest.mark.parametrize(
    ("kind", "name", "mime"),
    [
        ("audio", "voice.exe", "audio/mpeg"),  # extension
        ("audio", "voice.mp3", "text/html"),  # MIME
        ("audio", "clip.mp4", "video/mp4"),  # kind mismatch
        ("video", "noext", "video/mp4"),
        ("audio", "x.svg", "image/svg+xml"),
    ],
)
def test_rejects_wrong_claims(kind: str, name: str, mime: str) -> None:
    with pytest.raises(FileTypeError):
        resolve_type(kind, name, mime)


def test_rejects_disguised_content() -> None:
    with pytest.raises(FileTypeError):
        check_content(resolve_type("audio", "voice.mp3", "audio/mpeg"), HTML)
    with pytest.raises(FileTypeError):
        check_content(resolve_type("video", "clip.mp4", "video/mp4"), WEBM)  # webm bytes named .mp4


def test_display_name_strips_paths_and_controls() -> None:
    assert safe_display_name("../../etc/passwd") == "passwd"
    assert safe_display_name("C:\\Users\\a\\녹음 1.mp3") == "녹음 1.mp3"
    assert safe_display_name("a\x00b<>.mp3") == "ab.mp3"
    assert safe_display_name("...") == "media"


# --- keys & local storage ---
@pytest.mark.parametrize(
    "key", ["../x.mp3", "/abs/x.mp3", "a/../../x.mp3", "a\\b.mp3", "A/B.mp3", "a/b", ".tmp/x.mp3", "a//b.mp3"]
)
def test_rejects_unsafe_keys(key: str) -> None:
    with pytest.raises(StorageError):
        validate_key(key)


def test_local_storage_roundtrip(tmp_path: Path) -> None:
    storage = LocalStorage(str(tmp_path / "root"))
    src = tmp_path / "src.bin"
    src.write_bytes(MP3)
    key = f"{uuid.uuid4()}/{uuid.uuid4()}.mp3"
    info = storage.put_file(key, src, "audio/mpeg")
    assert info.size == len(MP3) and storage.exists(key)
    assert storage.local_path(key).read_bytes() == MP3  # type: ignore[union-attr]
    with pytest.raises(StorageError):
        storage.put_file(key, src, "audio/mpeg")  # never overwrites
    storage.delete(key)
    storage.delete(key)  # idempotent
    assert not storage.exists(key)
    assert storage.presigned_url(key, 60, None, "audio/mpeg") is None


def test_build_storage_selects_provider(tmp_path: Path) -> None:
    assert isinstance(build_storage(Settings(storage_path=str(tmp_path))), LocalStorage)
    s3 = build_storage(Settings(storage_provider="s3", s3_bucket="b", s3_region="us-east-1"))
    assert isinstance(s3, S3Storage) and s3.bucket == "b"
    with pytest.raises(ValueError):
        Settings(storage_provider="s3")  # bucket required


# --- S3 adapter (fake client, no network) ---
class FakeS3:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    def upload_fileobj(self, **kw: object) -> None:
        self.calls.append(("upload", {k: v for k, v in kw.items() if k != "Fileobj"}))

    def delete_object(self, **kw: object) -> None:
        self.calls.append(("delete", dict(kw)))

    def generate_presigned_url(self, **kw: object) -> str:
        self.calls.append(("presign", dict(kw)))
        return "https://bucket.example/signed"


def test_s3_storage_uses_bucket_key_and_encryption(tmp_path: Path) -> None:
    fake = FakeS3()
    s3 = S3Storage(fake, "media-bucket")
    src = tmp_path / "f"
    src.write_bytes(MP4)
    key = f"{uuid.uuid4()}/{uuid.uuid4()}.mp4"
    s3.put_file(key, src, "video/mp4")
    name, kw = fake.calls[0]
    assert name == "upload" and kw["Bucket"] == "media-bucket" and kw["Key"] == key
    assert kw["ExtraArgs"] == {"ContentType": "video/mp4", "ServerSideEncryption": "AES256"}
    assert s3.presigned_url(key, 120, "영상.mp4", "video/mp4") == "https://bucket.example/signed"
    _, presign = fake.calls[1]
    assert presign["ExpiresIn"] == 120 and presign["Params"]["Key"] == key
    with pytest.raises(StorageError):
        s3.delete("../escape.mp4")


# --- signed local links ---
def test_download_signature() -> None:
    s = Settings(jwt_secret_key=TEST_JWT_SECRET)  # type: ignore[arg-type]
    mid = uuid.uuid4()
    exp = int(time.time()) + 60
    sig = media_service.sign_download(s, mid, exp)
    media_service.check_download_signature(s, mid, exp, sig)
    for bad in [(uuid.uuid4(), exp, sig), (mid, exp + 1, sig), (mid, exp, sig[:-2] + "aa")]:
        with pytest.raises(AppError) as info:
            media_service.check_download_signature(s, *bad)
        assert info.value.code == "link_expired"
    past = int(time.time()) - 1
    with pytest.raises(AppError):
        media_service.check_download_signature(s, mid, past, media_service.sign_download(s, mid, past))
