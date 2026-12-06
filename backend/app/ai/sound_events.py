"""Sound-event detection for closed captions ([박수 소리], [사이렌 소리] …).

A tagging model scores short overlapping windows against AudioSet classes. Only the classes in
`SOUND_CLASSES` are used: each maps one or more AudioSet display names to a caption label. Speech,
singing and music classes are never mapped here (speech has its own stage; music is app.ai.music,
which reads the same window scores: the model runs once per job for both).

Post-processing (`events_from_scores`, model independent):
- a window counts when the best mapped class score reaches the class threshold;
- each window stands for its central hop interval, so boundaries are accurate to about one hop;
- active windows of the same label are merged across short gaps; events shorter than the class
  minimum are dropped (continuous sounds like rain need a few seconds, impulses don't);
- `needs_review` marks events whose best score is below `review_below`.

Scores are model outputs, not probabilities of being correct. The label says what was heard
("문 소리"), never why it happened. Nothing is produced for sounds the model did not score.
"""

import csv
import logging
import subprocess
import threading
import time
import wave
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from app.ai.providers.base import JobCanceledError, ProgressCallback, ProviderError

logger = logging.getLogger("app.ai")

SAMPLE_RATE = 16_000


@dataclass(frozen=True)
class SoundClass:
    key: str
    ko: str
    en: str
    audioset: tuple[str, ...]
    threshold: float | None = None  # None: the provider default (SOUND_THRESHOLD)
    min_seconds: float = 0.0  # events shorter than this are dropped
    merge_gap: float = 1.0  # same-label windows closer than this become one event


_CONTINUOUS = {"min_seconds": 2.0, "merge_gap": 2.0}

# Display names are AudioSet's (CC BY-SA 4.0 ontology); captions are our own wording.
SOUND_CLASSES: tuple[SoundClass, ...] = (
    # people
    SoundClass("applause", "박수 소리", "applause", ("Applause", "Clapping")),
    SoundClass("laughter", "웃음소리", "laughter",
               ("Laughter", "Baby laughter", "Giggle", "Belly laugh", "Chuckle, chortle")),
    SoundClass("crying", "우는 소리", "crying", ("Crying, sobbing", "Baby cry, infant cry", "Whimper")),
    SoundClass("cough", "기침 소리", "coughing", ("Cough",)),
    SoundClass("sneeze", "재채기 소리", "sneezing", ("Sneeze",)),
    SoundClass("cheering", "환호성", "cheering", ("Cheering",)),
    SoundClass("scream", "비명", "screaming", ("Screaming",)),
    # home
    SoundClass("door", "문 소리", "door", ("Door", "Sliding door")),
    SoundClass("slam", "쾅 하는 소리", "slam", ("Slam",)),
    SoundClass("knock", "노크 소리", "knocking", ("Knock",)),
    SoundClass("doorbell", "초인종 소리", "doorbell", ("Doorbell", "Ding-dong")),
    SoundClass("footsteps", "발걸음 소리", "footsteps", ("Walk, footsteps",), min_seconds=1.0),
    SoundClass("phone", "전화벨 소리", "phone ringing", ("Telephone bell ringing", "Ringtone")),
    SoundClass("typing", "키보드 치는 소리", "typing", ("Typing", "Computer keyboard"), min_seconds=1.0),
    SoundClass("typewriter", "타자기 소리", "typewriter", ("Typewriter",), min_seconds=1.0),
    SoundClass("water", "물 흐르는 소리", "running water",
               ("Water tap, faucet", "Sink (filling or washing)", "Bathtub (filling or washing)", "Pour"),
               **_CONTINUOUS),
    # traffic and alerts
    SoundClass("car", "자동차 소리", "car", ("Car", "Car passing by"), **_CONTINUOUS),
    SoundClass("horn", "경적 소리", "horn honking", ("Vehicle horn, car horn, honking", "Air horn, truck horn")),
    SoundClass("siren", "사이렌 소리", "siren",
               ("Siren", "Police car (siren)", "Ambulance (siren)", "Fire engine, fire truck (siren)",
                "Civil defense siren")),
    SoundClass("alarm", "경보음", "alarm",
               ("Alarm", "Alarm clock", "Smoke detector, smoke alarm", "Fire alarm", "Car alarm")),
    SoundClass("buzzer", "버저 소리", "buzzer", ("Buzzer",)),
    SoundClass("beep", "삐 소리", "beeping", ("Beep, bleep",)),
    SoundClass("train", "기차 소리", "train",
               ("Train", "Rail transport", "Railroad car, train wagon", "Train horn", "Train whistle",
                "Train wheels squealing"), **_CONTINUOUS),
    SoundClass("aircraft", "비행기 소리", "airplane",
               ("Aircraft", "Fixed-wing aircraft, airplane", "Aircraft engine", "Jet engine"), **_CONTINUOUS),
    SoundClass("helicopter", "헬리콥터 소리", "helicopter", ("Helicopter",), **_CONTINUOUS),
    # nature and animals
    SoundClass("rain", "빗소리", "rain", ("Rain", "Raindrop", "Rain on surface"), **_CONTINUOUS),
    SoundClass("thunder", "천둥소리", "thunder", ("Thunder", "Thunderstorm")),
    SoundClass("wind", "바람 소리", "wind", ("Wind",), **_CONTINUOUS),
    SoundClass("waves", "파도 소리", "waves", ("Ocean", "Waves, surf"), **_CONTINUOUS),
    SoundClass("birds", "새소리", "birds chirping", ("Bird", "Bird vocalization, bird call, bird song", "Chirp, tweet")),
    SoundClass("dog", "개 짖는 소리", "dog barking", ("Bark", "Bow-wow", "Yip", "Dog")),
    SoundClass("cat", "고양이 울음소리", "cat meowing", ("Meow", "Cat", "Caterwaul")),
    # impacts
    SoundClass("explosion", "폭발음", "explosion", ("Explosion",)),
    SoundClass("gunshot", "총소리", "gunshots", ("Gunshot, gunfire",)),
    SoundClass("shatter", "깨지는 소리", "shattering", ("Shatter", "Smash, crash")),
    SoundClass("bang", "쿵 하는 소리", "thud", ("Bang", "Thump, thud")),
)  # fmt: skip
# Measured on the STEP 03 test set (docs/AI_SYSTEM.md): detect from 0.2, auto-accept from 0.45.
DEFAULT_THRESHOLD = 0.2
DEFAULT_REVIEW_BELOW = 0.45


@dataclass(frozen=True)
class SoundEvent:
    start: float
    end: float
    key: str
    ko: str
    en: str
    source_class: str  # AudioSet class with the best score in the event
    score: float  # best window score (model output, not a probability of being right)
    needs_review: bool


class SoundDetectionFailedError(ProviderError):
    code = "sound_detection_failed"
    message = "효과음을 분석하지 못했어요. 음성 자막은 그대로 남겨 두었어요."


@dataclass(frozen=True)
class Tagging:
    """Raw window scores from one tagging run, shared by sound-event and music detection."""

    scores: "Sequence[Sequence[float]]"  # scores[w][c]: AudioSet class c in window w (starts at w * hop)
    labels: list[str]
    window: float
    hop: float
    duration: float


class AudioEventProvider(Protocol):
    name: str
    model: str

    def available(self) -> bool: ...

    def analyze(self, audio: Path, on_progress: ProgressCallback) -> Tagging:
        """Runs the model once over the whole file. `audio` is mono 16 kHz 16-bit WAV."""
        ...

    def events(self, tagging: Tagging) -> list[SoundEvent]:
        """Sound-event captions from an earlier `analyze` (no model call)."""
        ...

    def detect(self, audio: Path, on_progress: ProgressCallback) -> list[SoundEvent]:
        """`audio` is mono 16 kHz 16-bit WAV (from app.ai.audio)."""
        ...


class NoSoundDetection:
    name = "none"
    model = "none"

    def available(self) -> bool:
        return False

    def analyze(self, audio: Path, on_progress: ProgressCallback) -> Tagging:  # noqa: ARG002
        raise SoundDetectionFailedError()

    def events(self, tagging: Tagging) -> list[SoundEvent]:  # noqa: ARG002
        raise SoundDetectionFailedError()

    def detect(self, audio: Path, on_progress: ProgressCallback) -> list[SoundEvent]:  # noqa: ARG002
        raise SoundDetectionFailedError()


def active_classes(label_names: Sequence[str]) -> list[tuple[SoundClass, list[int]]]:
    """Mapped classes whose AudioSet names exist in this model's label list (others stay off)."""
    index = {name: i for i, name in enumerate(label_names)}
    out = []
    for cls in SOUND_CLASSES:
        ids = [index[n] for n in cls.audioset if n in index]
        if ids:
            out.append((cls, ids))
    return out


def events_from_scores(
    scores: "Sequence[Sequence[float]]",
    label_names: Sequence[str],
    window: float,
    hop: float,
    duration: float,
    threshold: float = DEFAULT_THRESHOLD,
    review_below: float = DEFAULT_REVIEW_BELOW,
) -> list[SoundEvent]:
    """`scores[w][c]`: score of AudioSet class c in window w (window w starts at w * hop)."""
    events: list[SoundEvent] = []
    for cls, ids in active_classes(label_names):
        limit = cls.threshold if cls.threshold is not None else threshold
        runs: list[list[tuple[float, float, float, int]]] = [[]]  # (start, end, score, class index)
        for w, row in enumerate(scores):
            best_id = max(ids, key=lambda i: row[i])  # noqa: B023 - used immediately
            score = float(row[best_id])
            if score < limit:
                continue
            center = w * hop + window / 2
            start = max(0.0, center - hop / 2) if w else 0.0
            end = min(duration, center + hop / 2)
            if runs[-1] and start - runs[-1][-1][1] > cls.merge_gap:
                runs.append([])
            runs[-1].append((start, end, score, best_id))
        for run in runs:
            if not run or run[-1][1] - run[0][0] + 1e-6 < cls.min_seconds:
                continue
            best = max(run, key=lambda r: r[2])
            events.append(SoundEvent(
                round(run[0][0], 3), round(run[-1][1], 3), cls.key, cls.ko, cls.en, label_names[best[3]],
                round(best[2], 3), best[2] < review_below,
            ))  # fmt: skip
    return sorted(events, key=lambda e: (e.start, e.key))


def read_samples(audio: Path) -> "object":
    import numpy as np

    # The pipeline's own WAV (16 kHz mono PCM16) is read directly; decoding it again with FFmpeg
    # gave the same samples at the cost of a subprocess and an extra copy of the whole file.
    try:
        with wave.open(str(audio), "rb") as w:
            direct = (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, SAMPLE_RATE)
            data = w.readframes(w.getnframes()) if direct else b""
    except (wave.Error, EOFError, OSError):
        direct = False
    if direct:
        samples = np.frombuffer(data, dtype=np.int16).astype(np.float32)
        del data
        samples *= 1.0 / 32768.0
        return samples

    from app.ai.audio import _tool

    raw = subprocess.run(  # noqa: S603 - fixed argument list, server-generated path
        [_tool("ffmpeg"), "-nostdin", "-loglevel", "error", "-i", str(audio), "-ac", "1", "-ar", str(SAMPLE_RATE),
         "-f", "s16le", "-"],
        capture_output=True, check=True, timeout=600,
    ).stdout  # fmt: skip
    samples = np.frombuffer(raw, dtype=np.int16).astype(np.float32)
    del raw
    samples *= 1.0 / 32768.0
    return samples


CED_RELEASE = "2024-04-19"  # sherpa-onnx conversion of the CED weights


def ced_dirname(size: str) -> str:
    return f"sherpa-onnx-ced-{size}-audio-tagging-{CED_RELEASE}"


CED_URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/audio-tagging-models/{name}.tar.bz2"

_engines: dict[tuple, object] = {}
_lock = threading.Lock()


class _WindowedProvider:
    """Shared loop: slide a window over the audio, score it, report real progress."""

    name = ""
    model = ""
    window = 1.0
    hop = 0.5
    threshold = DEFAULT_THRESHOLD
    review_below = DEFAULT_REVIEW_BELOW

    def _labels(self) -> list[str]:
        raise NotImplementedError

    def _score(self, chunk: "object") -> "Sequence[float]":
        raise NotImplementedError

    def analyze(self, audio: Path, on_progress: ProgressCallback) -> Tagging:
        import numpy as np

        try:
            labels = self._labels()
            samples = read_samples(audio)
            n = len(samples)  # type: ignore[arg-type]
            win, hop = int(self.window * SAMPLE_RATE), int(self.hop * SAMPLE_RATE)
            starts = list(range(0, max(n - win, 0) + 1, hop)) if n >= win else ([0] if n else [])
            rows = []
            started = time.monotonic()
            for i, s in enumerate(starts):
                # float32 rows: a 3-hour file is ~45 MB of scores instead of ~360 MB of Python floats.
                rows.append(np.asarray(self._score(samples[s : s + win]), dtype=np.float32))  # type: ignore[index]
                if i % 20 == 19 or i == len(starts) - 1:
                    on_progress((i + 1) / len(starts))
        except (JobCanceledError, ProviderError):
            raise
        except Exception as exc:
            logger.error("Audio tagging failed: %s", type(exc).__name__)
            raise SoundDetectionFailedError() from exc
        on_progress(1.0)
        logger.info("Audio tagging %s: %d windows in %.1fs", self.model, len(rows), time.monotonic() - started)
        scores = np.vstack(rows) if rows else np.zeros((0, len(labels)), np.float32)
        return Tagging(scores, labels, self.window, self.hop, n / SAMPLE_RATE)

    def events(self, tagging: Tagging) -> list[SoundEvent]:
        return events_from_scores(
            tagging.scores, tagging.labels, tagging.window, tagging.hop, tagging.duration, self.threshold,
            self.review_below,
        )  # fmt: skip

    def detect(self, audio: Path, on_progress: ProgressCallback) -> list[SoundEvent]:
        return self.events(self.analyze(audio, on_progress))


class CedProvider(_WindowedProvider):
    """CED (Apache-2.0 weights, mispeech) as converted by sherpa-onnx; runs on the bundled ONNX runtime."""

    name = "sherpa-onnx"
    window = 2.0  # CED scores rise sharply with context: 2 s windows, 0.5 s hop
    hop = 0.5

    def __init__(
        self,
        model_dir: Path,
        size: str = "tiny",
        num_threads: int = 2,
        threshold: float = DEFAULT_THRESHOLD,
        review_below: float = DEFAULT_REVIEW_BELOW,
    ) -> None:
        self._dir = model_dir / "sound" / ced_dirname(size)
        self._threads = num_threads
        self.model = f"ced-{size}-int8"
        self.version = CED_RELEASE
        self.threshold = threshold
        self.review_below = review_below

    def available(self) -> bool:
        try:
            import sherpa_onnx  # noqa: F401
        except ImportError:
            return False
        return (self._dir / "model.int8.onnx").is_file() and (self._dir / "class_labels_indices.csv").is_file()

    def _labels(self) -> list[str]:
        with (self._dir / "class_labels_indices.csv").open(encoding="utf-8") as f:
            return [r["display_name"] for r in csv.DictReader(f)]

    def _engine(self) -> object:
        key = ("ced", str(self._dir), self._threads)
        with _lock:
            if key not in _engines:
                import sherpa_onnx

                started = time.monotonic()
                _engines[key] = sherpa_onnx.AudioTagging(sherpa_onnx.AudioTaggingConfig(
                    model=sherpa_onnx.AudioTaggingModelConfig(ced=str(self._dir / "model.int8.onnx"),
                                                              num_threads=self._threads),
                    labels=str(self._dir / "class_labels_indices.csv"), top_k=len(self._labels()),
                ))  # fmt: skip
                logger.info("Loaded audio tagging %s in %.1fs", self.model, time.monotonic() - started)
            return _engines[key]

    def _score(self, chunk: "object") -> "Sequence[float]":
        engine = self._engine()
        stream = engine.create_stream()  # type: ignore[attr-defined]
        stream.accept_waveform(SAMPLE_RATE, chunk)
        row = [0.0] * len(self._labels_cache())
        for e in engine.compute(stream):  # type: ignore[attr-defined]
            row[e.index] = float(e.prob)
        return row

    def _labels_cache(self) -> list[str]:
        if not hasattr(self, "_label_list"):
            self._label_list = self._labels()
        return self._label_list
