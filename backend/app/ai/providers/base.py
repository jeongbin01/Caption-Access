"""The contract every speech-recognition provider implements.

Providers run only in the worker. They receive a mono 16 kHz WAV file and return timed
segments; they never write to the database. A provider that is not installed or configured
reports `available() == False` and raises `ProviderUnavailableError`; nothing here may
fabricate output.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol


class ProviderError(Exception):
    """Base class. `code` is stored in ai_jobs.error_code; `message` is safe to show users."""

    code = "ai_failed"
    message = "AI 처리 중 오류가 발생했어요."
    retryable = False


class ProviderUnavailableError(ProviderError):
    code = "ai_unavailable"
    message = "AI 자막 서비스가 아직 준비 중이에요."


class ProviderTransientError(ProviderError):
    """Temporary failure (overload, timeout): the job is retried with backoff."""

    code = "ai_temporary_failure"
    message = "AI 서버가 잠시 응답하지 않아요. 자동으로 다시 시도해요."
    retryable = True


class JobCanceledError(Exception):
    """Raised from a progress callback when the user canceled the job."""


@dataclass(frozen=True)
class Word:
    start: float  # seconds
    end: float
    text: str
    # Model token probability (0..1), not an accuracy estimate.
    probability: float | None = None


@dataclass(frozen=True)
class Segment:
    start: float  # seconds
    end: float
    text: str
    # Mean word probability from the model (0..1); a review hint, not a measured accuracy.
    confidence: float | None = None
    speaker: str | None = None
    words: tuple[Word, ...] = ()
    # Diarization could not tell the speaker reliably (no/weak match, mixed voices).
    speaker_uncertain: bool = False
    # Another speaker talks at the same time during part of this cue.
    overlap: bool = False


@dataclass(frozen=True)
class Transcript:
    language: str
    segments: list[Segment] = field(default_factory=list)
    # Detected-language probability when the language was auto-detected.
    language_probability: float | None = None
    duration_seconds: float | None = None


# Called with 0..1; may raise JobCanceledError to stop the provider early.
ProgressCallback = Callable[[float], None]


class TranscriptionProvider(Protocol):
    name: str
    model: str

    def available(self) -> bool: ...

    def transcribe(self, audio: Path, language: str, on_progress: ProgressCallback) -> Transcript:
        """`language` is a BCP-47 code or "auto"."""
        ...


class NotConfiguredProvider:
    """Used while no speech-recognition model is installed. Never produces results."""

    name = "none"
    model = "none"

    def available(self) -> bool:
        return False

    def transcribe(self, audio: Path, language: str, on_progress: ProgressCallback) -> Transcript:  # noqa: ARG002
        raise ProviderUnavailableError()
