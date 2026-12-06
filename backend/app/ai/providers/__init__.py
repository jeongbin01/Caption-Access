"""Swappable AI providers. Each one implements `TranscriptionProvider` and is selected by
settings (AI_PROVIDER); an unconfigured provider reports itself as unavailable instead of
returning fake output."""

from typing import TYPE_CHECKING

from app.ai.providers.base import (
    JobCanceledError,
    NotConfiguredProvider,
    ProgressCallback,
    ProviderError,
    ProviderTransientError,
    ProviderUnavailableError,
    Segment,
    Transcript,
    TranscriptionProvider,
    Word,
)
from app.core.config import Settings

if TYPE_CHECKING:
    from app.ai.diarization import DiarizationProvider
    from app.ai.music import MusicDetector
    from app.ai.sound_events import AudioEventProvider

# Features the pipeline can run once their provider is installed. The rest are shown as "준비 중".
PIPELINE_FEATURES = ("transcription", "diarization", "sound-description", "music-description")


_cached: dict[tuple, TranscriptionProvider] = {}


def get_provider(settings: Settings) -> TranscriptionProvider:
    if settings.ai_provider == "whisper":
        from pathlib import Path

        from app.ai.providers.whisper import WhisperProvider

        key = ("whisper", settings.whisper_model, settings.whisper_device, settings.whisper_compute_type,
               settings.whisper_cpu_threads, settings.ai_model_dir)  # fmt: skip
        if key not in _cached:
            _cached[key] = WhisperProvider(
                settings.whisper_model, settings.whisper_device, settings.whisper_compute_type,
                settings.whisper_cpu_threads, Path(settings.ai_model_dir),
            )  # fmt: skip
        return _cached[key]
    return NotConfiguredProvider()


def get_diarizer(settings: Settings) -> "DiarizationProvider":
    from pathlib import Path

    from app.ai.diarization import NoDiarization, SherpaDiarizationProvider

    if settings.diarization_provider != "sherpa-onnx":
        return NoDiarization()
    key = ("sherpa", settings.ai_model_dir, settings.diarization_embedding, settings.diarization_threshold,
           settings.diarization_num_speakers, settings.diarization_threads)  # fmt: skip
    if key not in _cached:
        _cached[key] = SherpaDiarizationProvider(  # type: ignore[assignment]
            Path(settings.ai_model_dir), settings.diarization_embedding, settings.diarization_threshold,
            settings.diarization_num_speakers, settings.diarization_threads,
        )  # fmt: skip
    return _cached[key]  # type: ignore[return-value]


def get_sound_detector(settings: Settings) -> "AudioEventProvider":
    from pathlib import Path

    from app.ai.sound_events import CedProvider, NoSoundDetection

    if settings.sound_provider == "none":
        return NoSoundDetection()
    size = settings.sound_provider.split("-", 1)[1]
    key = ("ced", settings.ai_model_dir, size, settings.sound_threads, settings.sound_threshold,
           settings.sound_review_below)  # fmt: skip
    if key not in _cached:
        _cached[key] = CedProvider(  # type: ignore[assignment]
            Path(settings.ai_model_dir), size, settings.sound_threads, settings.sound_threshold,
            settings.sound_review_below,
        )  # fmt: skip
    return _cached[key]  # type: ignore[return-value]


def get_music_detector(settings: Settings) -> "MusicDetector":
    """Wraps the sound-event tagger: one model, one inference run per job for effects and music."""
    from app.ai.music import MusicDetector

    key = ("music", settings.ai_model_dir, settings.sound_provider, settings.sound_threads, settings.sound_threshold,
           settings.sound_review_below, settings.music_threshold, settings.music_review_below,
           settings.music_min_seconds, settings.music_merge_gap)  # fmt: skip
    if key not in _cached:
        _cached[key] = MusicDetector(  # type: ignore[assignment]
            get_sound_detector(settings), settings.music_threshold, settings.music_review_below,
            settings.music_min_seconds, settings.music_merge_gap,
        )  # fmt: skip
    return _cached[key]  # type: ignore[return-value]


def ready_features(
    provider: TranscriptionProvider,
    diarizer: "DiarizationProvider",
    sound: "AudioEventProvider | None" = None,
    music: "MusicDetector | None" = None,
) -> frozenset[str]:
    """Features that can actually run now. Diarization needs speech recognition to attach to."""
    if not provider.available():
        return frozenset()
    ready = {"transcription"}
    if diarizer.available():
        ready.add("diarization")
    if sound is not None and sound.available():
        ready.add("sound-description")
    if music is not None and music.available():
        ready.add("music-description")
    return frozenset(ready)


__all__ = [
    "PIPELINE_FEATURES",
    "JobCanceledError",
    "NotConfiguredProvider",
    "ProgressCallback",
    "ProviderError",
    "ProviderTransientError",
    "ProviderUnavailableError",
    "Segment",
    "Transcript",
    "TranscriptionProvider",
    "Word",
    "get_diarizer",
    "get_music_detector",
    "get_provider",
    "get_sound_detector",
    "ready_features",
]
