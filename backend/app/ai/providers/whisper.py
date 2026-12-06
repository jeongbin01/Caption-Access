"""Local speech recognition with faster-whisper (CTranslate2) and its built-in Silero VAD.

- Runs fully on this server: audio never leaves the worker.
- The model is read only from the model cache volume (`AI_MODEL_DIR`); it is downloaded once with
  `python -m app.ai.models download`, never while serving a job (`local_files_only=True`).
- `available()` is True only when the package is installed and the model files are present.
- The loaded model is kept per worker process and reused across jobs.
- Progress is the position of the last decoded segment over the audio length (real, not a timer).
"""

import logging
import threading
import time
from pathlib import Path

from app.ai.captions import CueLimits, split_into_cues
from app.ai.providers.base import (
    JobCanceledError,
    ProgressCallback,
    ProviderError,
    ProviderUnavailableError,
    Segment,
    Transcript,
    Word,
)

logger = logging.getLogger("app.ai")

_models: dict[tuple[str, str, str, int], object] = {}
_lock = threading.Lock()


def _f(value: object) -> float:
    return round(float(value), 3)  # type: ignore[arg-type]


class TranscriptionFailedError(ProviderError):
    code = "transcription_failed"
    message = "음성 인식 중 오류가 발생했어요. 다시 시도해 주세요."


def model_path(model: str, model_dir: Path) -> Path | None:
    """Local folder of a downloaded model, or None. Never touches the network."""
    try:
        from faster_whisper.utils import download_model
    except ImportError:
        return None
    try:
        return Path(download_model(model, cache_dir=str(model_dir / "whisper"), local_files_only=True))
    except Exception:  # missing files raise various huggingface_hub errors
        return None


def download(model: str, model_dir: Path) -> Path:
    from faster_whisper.utils import download_model

    return Path(download_model(model, cache_dir=str(model_dir / "whisper")))


class WhisperProvider:
    name = "whisper"

    def __init__(self, model: str, device: str, compute_type: str, cpu_threads: int, model_dir: Path) -> None:
        self.model = f"faster-whisper-{model}"
        self._size = model
        self._device = device
        self._compute_type = compute_type
        self._cpu_threads = cpu_threads
        self._model_dir = model_dir
        self._checked_at = 0.0
        self._available = False

    def available(self) -> bool:
        # Cheap file check, cached briefly (the status endpoint calls this on every request).
        now = time.monotonic()
        if now - self._checked_at > 30:
            self._available = model_path(self._size, self._model_dir) is not None
            self._checked_at = now
        return self._available

    def _load(self) -> object:
        key = (self._size, self._device, self._compute_type, self._cpu_threads)
        with _lock:
            if key not in _models:
                path = model_path(self._size, self._model_dir)
                if path is None:
                    raise ProviderUnavailableError()
                from faster_whisper import WhisperModel

                started = time.monotonic()
                _models[key] = WhisperModel(
                    str(path), device=self._device, compute_type=self._compute_type, cpu_threads=self._cpu_threads
                )
                logger.info("Loaded %s (%s/%s) in %.1fs", self.model, self._device, self._compute_type,
                            time.monotonic() - started)  # fmt: skip
            return _models[key]

    def transcribe(self, audio: Path, language: str, on_progress: ProgressCallback) -> Transcript:
        model = self._load()
        lang = None if language == "auto" else language.split("-")[0]
        try:
            segments, info = model.transcribe(  # type: ignore[attr-defined]
                str(audio),
                language=lang,
                task="transcribe",
                beam_size=5,
                vad_filter=True,
                vad_parameters={"min_silence_duration_ms": 500},
                word_timestamps=True,
                # Stops one hallucinated line from repeating through the rest of a long file.
                condition_on_previous_text=False,
            )
            duration = float(info.duration or 0.0)
            raw: list[Segment] = []
            for seg in segments:  # decoding happens while iterating
                # CTranslate2 returns numpy floats; store plain floats (DB driver and JSON safe).
                words = tuple(Word(_f(w.start), _f(w.end), str(w.word), _f(w.probability)) for w in (seg.words or []))
                raw.append(Segment(_f(seg.start), _f(seg.end), str(seg.text).strip(), words=words))
                if duration > 0:
                    on_progress(min(1.0, float(seg.end) / duration))
        except (ProviderError, JobCanceledError):
            raise
        except Exception as exc:
            logger.error("Whisper transcription failed: %s", type(exc).__name__)
            raise TranscriptionFailedError() from exc
        on_progress(1.0)
        detected = info.language or (lang or "und")
        cues = split_into_cues(raw, CueLimits.for_language(detected))
        return Transcript(
            language=detected,
            segments=cues,
            language_probability=_f(info.language_probability) if lang is None else None,
            duration_seconds=duration,
        )
