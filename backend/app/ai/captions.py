"""Turns recognized speech (segments with word timestamps) into caption-sized cues.

Whisper segments follow its 30 s decoding windows, not sentences or reading limits, so the
words are regrouped: one sentence per cue where possible, split further when a cue gets too
long to read or a pause separates the words. Timing always comes from the word timestamps;
nothing is invented or stretched here.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from app.ai.providers.base import Segment, Word

SENTENCE_END = (".", "?", "!", "。", "？", "！", "…")
CLAUSE_END = (",", "，", "、", ";", ":")
# Korean/Japanese/Chinese captions hold fewer characters per line than Latin text.
DENSE_LANGUAGES = ("ko", "ja", "zh")


@dataclass(frozen=True)
class CueLimits:
    max_chars: int = 84  # two lines of 42
    max_seconds: float = 7.0
    pause_seconds: float = 1.2  # a silence this long always starts a new cue

    @classmethod
    def for_language(cls, language: str) -> "CueLimits":
        if language.split("-")[0] in DENSE_LANGUAGES:
            return cls(max_chars=40)  # two lines of 20
        return cls()


def _text(words: Iterable[Word]) -> str:
    return " ".join("".join(w.text for w in words).split())


def cue_from_words(words: list[Word], speaker: str | None = None) -> Segment:
    probs = [w.probability for w in words if w.probability is not None]
    return Segment(
        start=words[0].start,
        end=words[-1].end,
        text=_text(words),
        confidence=round(sum(probs) / len(probs), 3) if probs else None,
        speaker=speaker,
        words=tuple(words),
    )


def _best_break(words: list[Word]) -> int:
    """Index after which to cut an over-long run: last sentence end, else last clause end, else half."""
    for marks in (SENTENCE_END, CLAUSE_END):
        for i in range(len(words) - 2, -1, -1):
            if words[i].text.strip().endswith(marks):
                return i + 1
    return max(1, len(words) // 2)


def split_into_cues(segments: Iterable[Segment], limits: CueLimits) -> list[Segment]:
    cues: list[Segment] = []
    for segment in segments:
        if not segment.words:
            if segment.text.strip():
                cues.append(segment)
            continue
        run: list[Word] = []
        for word in segment.words:
            if not word.text.strip():
                continue
            if run and word.start - run[-1].end >= limits.pause_seconds:
                cues.append(cue_from_words(run, segment.speaker))
                run = []
            candidate = [*run, word]
            too_long = len(_text(candidate)) > limits.max_chars or word.end - candidate[0].start > limits.max_seconds
            if run and too_long:
                cut = _best_break(candidate)
                cues.append(cue_from_words(candidate[:cut], segment.speaker))
                run = candidate[cut:]
            else:
                run = candidate
            if run and run[-1].text.strip().endswith(SENTENCE_END):
                cues.append(cue_from_words(run, segment.speaker))
                run = []
        if run:
            cues.append(cue_from_words(run, segment.speaker))
    # Word timestamps can overlap by a few ms across segment edges: keep cues in order and disjoint.
    cleaned: list[Segment] = []
    for cue in sorted(cues, key=lambda c: c.start):
        start = max(cue.start, cleaned[-1].end) if cleaned else cue.start
        if cue.end - start < 0.05 or not cue.text:
            if cleaned and cue.text:  # too short to stand alone: attach to the previous cue
                prev = cleaned.pop()
                cue = cue_from_words([*prev.words, *cue.words], prev.speaker) if prev.words and cue.words else prev
                cleaned.append(cue)
            continue
        cleaned.append(Segment(start, cue.end, cue.text, cue.confidence, cue.speaker, cue.words))
    return cleaned
