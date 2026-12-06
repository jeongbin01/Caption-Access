"""Files on local disk (in Docker: the `app-data` volume at /data/storage)."""

import os
import shutil
from pathlib import Path

from app.storage.base import ObjectInfo, StorageError, validate_key


class LocalStorage:
    bucket = "local"

    def __init__(self, root: str) -> None:
        self.root = Path(root).resolve()

    def _path(self, key: str) -> Path:
        path = (self.root / validate_key(key)).resolve()
        # Defense in depth: even a valid-looking key must stay inside the root.
        if self.root not in path.parents:
            raise StorageError("storage key escapes root")
        return path

    def tmp_dir(self) -> Path:
        path = self.root / ".tmp"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def put_file(self, key: str, source: Path, content_type: str) -> ObjectInfo:  # noqa: ARG002
        target = self._path(key)
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                raise StorageError("object already exists")  # keys are unique; never overwrite
            staged = target.with_name(f".{target.name}.part")
            shutil.copyfile(source, staged)
            os.replace(staged, target)  # atomic on the same filesystem
            os.chmod(target, 0o640)
            return ObjectInfo(key, target.stat().st_size)
        except OSError as exc:
            raise StorageError(type(exc).__name__) from exc

    def delete(self, key: str) -> None:
        try:
            self._path(key).unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError(type(exc).__name__) from exc

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def download_to(self, key: str, dest: Path) -> None:
        try:
            shutil.copyfile(self._path(key), dest)
        except OSError as exc:
            raise StorageError(type(exc).__name__) from exc

    def local_path(self, key: str) -> Path | None:
        return self._path(key)

    def presigned_url(self, key: str, expires_in: int, filename: str | None, content_type: str) -> str | None:  # noqa: ARG002
        return None  # the API serves local files through its own signed URL
