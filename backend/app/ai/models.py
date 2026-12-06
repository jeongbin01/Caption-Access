"""One-time model download into the model cache volume (AI_MODEL_DIR).

    docker compose exec worker python -m app.ai.models download            # configured models
    docker compose exec worker python -m app.ai.models download-embedding wespeaker-resnet34
    docker compose exec worker python -m app.ai.models status

Jobs never download: a provider whose files are missing reports itself unavailable.
"""

import hashlib
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

from app.ai.diarization import (
    EMBEDDING_MODELS,
    SEGMENTATION_DIR,
    SEGMENTATION_URL,
    embedding_path,
    segmentation_path,
)
from app.ai.sound_events import CED_URL, ced_dirname
from app.core.config import Settings, get_settings


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _fetch(url: str, dst: Path) -> None:
    if not url.startswith("https://"):
        raise ValueError("only https downloads")
    tmp = dst.with_suffix(dst.suffix + ".part")
    with urllib.request.urlopen(url, timeout=120) as res, tmp.open("wb") as out:  # noqa: S310 - fixed https URLs
        shutil.copyfileobj(res, out)
    tmp.replace(dst)


def download_segmentation(root: Path) -> Path:
    target = segmentation_path(root)
    if target.is_file():
        return target
    base = root / "diarization"
    base.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "seg.tar.bz2"
        _fetch(SEGMENTATION_URL, archive)
        with tarfile.open(archive) as tar:
            members = [m for m in tar.getmembers() if m.name.startswith(SEGMENTATION_DIR + "/")]
            tar.extractall(base, members=members, filter="data")  # data filter blocks path traversal/links
    return target


def download_embedding(root: Path, key: str) -> Path:
    target = embedding_path(root, key)
    if not target.is_file():
        target.parent.mkdir(parents=True, exist_ok=True)
        _fetch(EMBEDDING_MODELS[key].url, target)
    return target


def download_sound(root: Path, size: str) -> Path:
    """CED via sherpa-onnx: keeps only the int8 model, labels and README (Apache-2.0 weights)."""
    name = ced_dirname(size)
    target = root / "sound" / name / "model.int8.onnx"
    if target.is_file():
        return target
    (root / "sound").mkdir(parents=True, exist_ok=True)
    keep = {f"{name}/model.int8.onnx", f"{name}/class_labels_indices.csv", f"{name}/README.md"}
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "ced.tar.bz2"
        _fetch(CED_URL.format(name=name), archive)
        with tarfile.open(archive) as tar:
            tar.extractall(root / "sound", members=[m for m in tar.getmembers() if m.name in keep], filter="data")
    return target


def _report(label: str, path: Path | None) -> None:
    if path is None or not path.is_file():
        print(f"{label}: missing")
        return
    size = path.stat().st_size / 1e6 if path.is_file() else 0
    print(f"{label}: ready {path} ({size:.1f} MB, sha256 {_sha256(path)[:16]}…)")


def status(settings: Settings) -> bool:
    root = Path(settings.ai_model_dir)
    ok = True
    if settings.ai_provider == "whisper":
        from app.ai.providers.whisper import model_path

        path = model_path(settings.whisper_model, root)
        print(f"whisper {settings.whisper_model}: {'ready ' + str(path) if path else 'missing'}")
        ok &= path is not None
    if settings.diarization_provider == "sherpa-onnx":
        seg = segmentation_path(root)
        _report("diarization segmentation (pyannote 3.0, MIT)", seg)
        for key, model in EMBEDDING_MODELS.items():
            path = embedding_path(root, key)
            active = " [active]" if key == settings.diarization_embedding else ""
            if path.is_file() or active:
                _report(f"diarization embedding {key}{active} ({model.license})", path)
        ok &= seg.is_file() and embedding_path(root, settings.diarization_embedding).is_file()
    if settings.sound_provider != "none":
        size = settings.sound_provider.split("-", 1)[1]
        path = root / "sound" / ced_dirname(size) / "model.int8.onnx"
        _report(f"sound events ced-{size} int8 (Apache-2.0, mispeech/ced-{size})", path)
        ok &= path.is_file()
    return ok


def main(argv: list[str]) -> int:
    settings = get_settings()
    root = Path(settings.ai_model_dir)
    command = argv[1] if len(argv) > 1 else "status"
    if command == "download":
        if settings.ai_provider == "whisper":
            from app.ai.providers.whisper import download

            print(f"whisper {settings.whisper_model}: {download(settings.whisper_model, root)}")
        if settings.diarization_provider == "sherpa-onnx":
            download_segmentation(root)
            download_embedding(root, settings.diarization_embedding)
        if settings.sound_provider != "none":
            download_sound(root, settings.sound_provider.split("-", 1)[1])
    elif command == "download-embedding" and len(argv) > 2 and argv[2] in EMBEDDING_MODELS:
        download_embedding(root, argv[2])
    elif command != "status":
        print(__doc__)
        return 2
    return 0 if status(settings) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
