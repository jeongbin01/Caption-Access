"""Storage interface and key rules."""

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

# <uuid>/<uuid>.<ext> or <bucket-ish prefix>/<uuid>/<uuid>.<ext>: lowercase, no "..", no leading "/".
_KEY = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}(/[a-z0-9][a-z0-9_-]{0,62}){0,3}\.[a-z0-9]{1,8}$")


class StorageError(Exception):
    """Storage backend failed (disk, network). Never carries file contents or credentials."""


def validate_key(key: str) -> str:
    if not _KEY.fullmatch(key) or ".." in key or "\\" in key:
        raise StorageError("invalid storage key")
    return key


@dataclass(frozen=True)
class ObjectInfo:
    key: str
    size: int


class Storage(Protocol):
    bucket: str
    """Name recorded in media_assets.storage_bucket."""

    def put_file(self, key: str, source: Path, content_type: str) -> ObjectInfo:
        """Stores a finished local temp file under `key` (atomically where possible)."""
        ...

    def delete(self, key: str) -> None:
        """Removes the object. Missing objects are not an error."""
        ...

    def exists(self, key: str) -> bool: ...

    def download_to(self, key: str, dest: Path) -> None:
        """Copies the object to a local file (the AI worker reads media from disk)."""
        ...

    def local_path(self, key: str) -> Path | None:
        """Path to serve the file directly, or None when the backend hands out its own URLs."""
        ...

    def presigned_url(self, key: str, expires_in: int, filename: str | None, content_type: str) -> str | None:
        """Time-limited direct download URL, or None when the API must stream the file itself."""
        ...
