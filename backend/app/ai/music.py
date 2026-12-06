"""Music captions ([음악이 흐름], [피아노 연주] …) from the sound-event model's window scores.

There is no second model: CED-tiny already scores AudioSet's "Music" and instrument classes in
every window it rates for sound events, so music detection reads the same `Tagging` (one model
run per job, see app.ai.sound_events.Tagging).

What is decided from the scores (measured on the STEP 04 test set, docs/AI_SYSTEM.md):
- music is present in a window when the "Music" score reaches `threshold`;
- active windows merge across gaps up to `merge_gap` (speech over music dips the score for a
  window or two); segments shorter than `min_seconds` are dropped (single-window spikes from
  buzzers and sirens);
- each window stands for its central hop interval, so start and end are accurate to about one hop
  plus the window's own reach (about ±1 s with 2 s windows), not to the sample;
- an instrument is named only when its family score is high across the segment and clearly ahead
  of the other families; otherwise the caption stays generic;
- `background_candidate` marks music that runs under speech. It does not change the caption:
  whether it is background music is the editor's call;
- `needs_review` marks segments whose mean "Music" score is below `review_below` (music under
  speech, or sounds the model hesitates to call music).

Never produced: titles, artists, genres, moods, or instruments outside `INSTRUMENTS`.
Orchestra, electronic music, singing and AudioSet's "Background music" class scored too low on
real recordings to be trusted, so they are not used.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from app.ai.providers.base import ProviderError
from app.ai.sound_events import AudioEventProvider, Tagging

MUSIC_CLASS = "Music"
SPEECH_CLASSES = ("Speech", "Male speech, man speaking", "Female speech, woman speaking", "Narration, monologue")


@dataclass(frozen=True)
class Instrument:
    key: str
    ko: str
    en: str
    audioset: tuple[str, ...]


# Only families verified on real recordings (STEP 04): piano, guitar, violin, drums.
INSTRUMENTS: tuple[Instrument, ...] = (
    Instrument("piano", "피아노 연주", "Piano playing", ("Piano", "Electric piano")),
    Instrument(
        "guitar", "기타 연주", "Guitar playing", ("Guitar", "Acoustic guitar", "Electric guitar", "Bass guitar")
    ),
    Instrument("violin", "바이올린 연주", "Violin playing", ("Violin, fiddle",)),
    Instrument("drums", "드럼 연주", "Drums playing", ("Drum", "Drum kit", "Snare drum", "Bass drum", "Drum roll")),
)
GENERIC = ("music", "음악이 흐름", "Music playing")
# Wording for start/end markers and the background-music candidate; STEP 05 decides how cues use them.
MARKERS = {"start": {"ko": "음악 시작", "en": "Music starts"}, "end": {"ko": "음악 종료", "en": "Music ends"}}
BACKGROUND_LABELS = {"ko": "배경음악", "en": "Background music"}

DEFAULT_THRESHOLD = 0.3
DEFAULT_REVIEW_BELOW = 0.5
DEFAULT_MIN_SECONDS = 3.0
DEFAULT_MERGE_GAP = 1.5
INSTRUMENT_MIN = 0.4  # mean family score across the segment
INSTRUMENT_MARGIN = 0.2  # lead over the next family
SPEECH_MIN = 0.3  # a window "has speech" from this score
BACKGROUND_SHARE = 0.3  # share of the segment's windows with speech


@dataclass(frozen=True)
class MusicSegment:
    start: float
    end: float
    key: str  # "music" or an instrument key
    ko: str
    en: str
    score: float  # mean "Music" score over the segment's active windows (model output, not a probability)
    peak_score: float
    instrument_class: str | None  # best AudioSet class of the named instrument
    instrument_score: float | None  # mean family score across the segment
    background_candidate: bool
    needs_review: bool
    source_class: str = MUSIC_CLASS


class MusicDetectionFailedError(ProviderError):
    code = "music_detection_failed"
    message = "음악을 분석하지 못했어요. 음성·효과음 자막은 그대로 남겨 두었어요."


def _ids(index: dict[str, int], names: Sequence[str]) -> list[int]:
    return [index[n] for n in names if n in index]


def music_from_scores(
    scores: "Sequence[Sequence[float]]",
    label_names: Sequence[str],
    window: float,
    hop: float,
    duration: float,
    threshold: float = DEFAULT_THRESHOLD,
    review_below: float = DEFAULT_REVIEW_BELOW,
    min_seconds: float = DEFAULT_MIN_SECONDS,
    merge_gap: float = DEFAULT_MERGE_GAP,
) -> list[MusicSegment]:
    """`scores[w][c]`: score of AudioSet class c in window w (window w starts at w * hop)."""
    index = {name: i for i, name in enumerate(label_names)}
    if MUSIC_CLASS not in index or duration <= 0:
        return []
    music_id = index[MUSIC_CLASS]
    speech_ids = _ids(index, SPEECH_CLASSES)
    families = [(inst, ids) for inst in INSTRUMENTS if (ids := _ids(index, inst.audioset))]
    last = len(scores) - 1

    runs: list[list[tuple[float, float, int]]] = [[]]  # (start, end, window)
    for w, row in enumerate(scores):
        if float(row[music_id]) < threshold:
            continue
        center = w * hop + window / 2
        start = 0.0 if w == 0 else max(0.0, center - hop / 2)
        end = duration if w == last else min(duration, center + hop / 2)
        if runs[-1] and start - runs[-1][-1][1] > merge_gap:
            runs.append([])
        runs[-1].append((start, end, w))

    out: list[MusicSegment] = []
    for run in runs:
        if not run:
            continue
        start, end = run[0][0], run[-1][1]
        if end - start + 1e-6 < min_seconds:
            continue
        # Windows inside the merged span, including short dips that were bridged.
        span = [scores[w] for w in range(run[0][2], run[-1][2] + 1)]
        active = [float(scores[w][music_id]) for _, _, w in run]
        mean = sum(active) / len(active)

        ranked = sorted(
            ((sum(max(float(r[i]) for i in ids) for r in span) / len(span), inst, ids) for inst, ids in families),
            key=lambda t: -t[0],
        )
        inst_score, inst, inst_class = None, None, None
        if (
            ranked
            and ranked[0][0] >= INSTRUMENT_MIN
            and (len(ranked) == 1 or ranked[0][0] - ranked[1][0] >= INSTRUMENT_MARGIN)
        ):
            inst_score, inst, ids = ranked[0]
            inst_class = label_names[max(ids, key=lambda i: sum(float(r[i]) for r in span))]

        with_speech = sum(1 for r in span if speech_ids and max(float(r[i]) for i in speech_ids) >= SPEECH_MIN)
        key, ko, en = (inst.key, inst.ko, inst.en) if inst else GENERIC
        out.append(MusicSegment(
            round(start, 3), round(end, 3), key, ko, en, round(mean, 3), round(max(active), 3), inst_class,
            round(inst_score, 3) if inst_score is not None else None, with_speech / len(span) >= BACKGROUND_SHARE,
            mean < review_below,
        ))  # fmt: skip
    return out


class MusicDetector:
    """Music detection on top of the sound-event tagger: same model, same run, no extra memory."""

    def __init__(
        self,
        tagger: AudioEventProvider,
        threshold: float = DEFAULT_THRESHOLD,
        review_below: float = DEFAULT_REVIEW_BELOW,
        min_seconds: float = DEFAULT_MIN_SECONDS,
        merge_gap: float = DEFAULT_MERGE_GAP,
    ) -> None:
        self.tagger = tagger
        self.threshold = threshold
        self.review_below = review_below
        self.min_seconds = min_seconds
        self.merge_gap = merge_gap

    @property
    def name(self) -> str:
        return self.tagger.name

    @property
    def model(self) -> str:
        return self.tagger.model

    @property
    def model_version(self) -> str | None:
        return getattr(self.tagger, "version", None)

    def available(self) -> bool:
        return self.tagger.available()

    def segments(self, tagging: Tagging) -> list[MusicSegment]:
        return music_from_scores(
            tagging.scores, tagging.labels, tagging.window, tagging.hop, tagging.duration, self.threshold,
            self.review_below, self.min_seconds, self.merge_gap,
        )  # fmt: skip
