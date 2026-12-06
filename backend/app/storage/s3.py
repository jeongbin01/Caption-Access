"""S3-compatible object storage (AWS S3, Cloudflare R2, MinIO, ...)."""

from pathlib import Path
from typing import Any
from urllib.parse import quote

from app.core.config import Settings
from app.storage.base import ObjectInfo, StorageError, validate_key


class S3Storage:
    def __init__(self, client: Any, bucket: str) -> None:
        self._s3 = client
        self.bucket = bucket

    @classmethod
    def from_settings(cls, settings: Settings) -> "S3Storage":
        import boto3
        from botocore.config import Config

        client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url,
            region_name=settings.s3_region,
            aws_access_key_id=settings.s3_access_key_id,
            aws_secret_access_key=(
                settings.s3_secret_access_key.get_secret_value() if settings.s3_secret_access_key else None
            ),
            config=Config(signature_version="s3v4", retries={"max_attempts": 3}, connect_timeout=5, read_timeout=60),
        )
        return cls(client, settings.s3_bucket or "")

    def _call(self, fn: str, **kwargs: Any) -> Any:
        from botocore.exceptions import BotoCoreError, ClientError

        try:
            return getattr(self._s3, fn)(**kwargs)
        except (BotoCoreError, ClientError) as exc:
            raise StorageError(type(exc).__name__) from exc

    def put_file(self, key: str, source: Path, content_type: str) -> ObjectInfo:
        validate_key(key)
        with source.open("rb") as fh:
            self._call(
                "upload_fileobj",
                Fileobj=fh,
                Bucket=self.bucket,
                Key=key,
                ExtraArgs={"ContentType": content_type, "ServerSideEncryption": "AES256"},
            )
        return ObjectInfo(key, source.stat().st_size)

    def delete(self, key: str) -> None:
        self._call("delete_object", Bucket=self.bucket, Key=validate_key(key))

    def exists(self, key: str) -> bool:
        from botocore.exceptions import ClientError

        try:
            self._s3.head_object(Bucket=self.bucket, Key=validate_key(key))
            return True
        except ClientError:
            return False

    def download_to(self, key: str, dest: Path) -> None:
        self._call("download_file", Bucket=self.bucket, Key=validate_key(key), Filename=str(dest))

    def local_path(self, key: str) -> Path | None:  # noqa: ARG002
        return None

    def presigned_url(self, key: str, expires_in: int, filename: str | None, content_type: str) -> str | None:
        params: dict[str, Any] = {"Bucket": self.bucket, "Key": validate_key(key), "ResponseContentType": content_type}
        if filename:
            params["ResponseContentDisposition"] = f"inline; filename*=UTF-8''{quote(filename)}"
        return self._call("generate_presigned_url", ClientMethod="get_object", Params=params, ExpiresIn=expires_in)
