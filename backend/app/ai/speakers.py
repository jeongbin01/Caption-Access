"""Attach diarization speaker turns to recognized cues, word by word.

- Each word takes the speaker whose turns overlap it most. A word that no turn covers takes the
  nearest turn within `snap_seconds` (marked uncertain) or none.
- A cue whose words belong to different speakers is split at the change when every part is
  long enough to read; short stray words join the surrounding speaker instead.
- `speaker_uncertain` marks cues where the match is weak, mixed or missing. `overlap` marks cues
  where a second speaker talks at the same time. Both go to review; nothing is dropped.
- Labels are SPEAKER_01, SPEAKER_02 … in order of first appearance. They only separate voices in
  this file and say nothing about who the person is.
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace

from app.ai.captions import cue_from_words
from app.ai.diarization import SpeakerTurn
from app.ai.providers.base import Segment, Word


@dataclass(frozen=True)
class MappingLimits:
    snap_seconds: float = 0.3
    overlap_share: float = 0.3  # 2nd speaker covering this share of a word = overlapped speech
    min_part_seconds: float = 0.4  # shorter speaker runs are not split into their own cue
    min_part_words: int = 2
    uncertain_share: float = 0.3  # cue uncertain when this share of its time is unmatched/mixed


def speaker_labels(turns: Sequence[SpeakerTurn]) -> dict[int, str]:
    labels: dict[int, str] = {}
    for t in sorted(turns, key=lambda t: t.start):
        if t.speaker not in labels:
            labels[t.speaker] = f"SPEAKER_{len(labels) + 1:02d}"
    return labels


@dataclass(frozen=True)
class _WordMatch:
    word: Word
    speaker: str | None
    sure: bool
    overlap: bool


def _match(word: Word, turns: Sequence[SpeakerTurn], labels: dict[int, str], limits: MappingLimits) -> _WordMatch:
    length = max(word.end - word.start, 1e-3)
    cover: dict[int, float] = {}
    for t in turns:
        if t.end <= word.start or t.start >= word.end:
            continue
        cover[t.speaker] = cover.get(t.speaker, 0.0) + min(t.end, word.end) - max(t.start, word.start)
    if cover:
        ranked = sorted(cover.items(), key=lambda kv: kv[1], reverse=True)
        best, best_cover = ranked[0]
        second = ranked[1][1] if len(ranked) > 1 else 0.0
        overlap = second >= limits.overlap_share * length and second >= 0.05
        return _WordMatch(word, labels[best], sure=best_cover >= 0.5 * length and not overlap, overlap=overlap)
    gaps = [(max(t.start - word.end, word.start - t.end), t) for t in turns]
    near = min(gaps, key=lambda g: g[0], default=None)
    if near is not None and near[0] <= limits.snap_seconds:
        return _WordMatch(word, labels[near[1].speaker], sure=False, overlap=False)
    return _WordMatch(word, None, sure=False, overlap=False)


def _runs(matches: list[_WordMatch], limits: MappingLimits) -> list[list[_WordMatch]]:
    runs: list[list[_WordMatch]] = []
    for m in matches:
        if runs and runs[-1][-1].speaker == m.speaker:
            runs[-1].append(m)
        else:
            runs.append([m])

    def small(run: list[_WordMatch]) -> bool:
        span = run[-1].word.end - run[0].word.start
        return span < limits.min_part_seconds or len(run) < limits.min_part_words

    # Fold short runs (a stray word, a one-word interjection inside a sentence) into a neighbour.
    changed = True
    while changed and len(runs) > 1:
        changed = False
        for i, run in enumerate(runs):
            if not small(run):
                continue
            j = i - 1 if i > 0 else i + 1
            if 0 < i < len(runs) - 1 and len(runs[i + 1]) > len(runs[i - 1]):
                j = i + 1
            target = runs[j]
            merged = [*target, *run] if j < i else [*run, *target]
            # Keep the neighbour's speaker; the folded words become uncertain.
            merged = [
                m if m.speaker == target[0].speaker else _WordMatch(m.word, target[0].speaker, False, m.overlap)
                for m in merged
            ]
            runs[min(i, j)] = merged
            del runs[max(i, j)]
            changed = True
            break
    return runs


def _part(run: list[_WordMatch], limits: MappingLimits) -> Segment:
    cue = cue_from_words([m.word for m in run], run[0].speaker)
    total = sum(max(m.word.end - m.word.start, 1e-3) for m in run)
    unsure = sum(max(m.word.end - m.word.start, 1e-3) for m in run if not m.sure)
    overlapped = sum(max(m.word.end - m.word.start, 1e-3) for m in run if m.overlap)
    return replace(
        cue,
        speaker_uncertain=run[0].speaker is None or unsure / total >= limits.uncertain_share,
        overlap=overlapped / total >= limits.uncertain_share,
    )


def assign_speakers(
    cues: Sequence[Segment], turns: Sequence[SpeakerTurn], limits: MappingLimits | None = None
) -> list[Segment]:
    limits = limits or MappingLimits()
    if not turns:
        return [replace(c, speaker=None, speaker_uncertain=True) for c in cues]
    labels = speaker_labels(turns)
    out: list[Segment] = []
    for cue in cues:
        words = [w for w in cue.words if w.text.strip()]
        if not words:
            out.append(replace(cue, speaker=None, speaker_uncertain=True))
            continue
        for run in _runs([_match(w, turns, labels, limits) for w in words], limits):
            out.append(_part(run, limits))
    return out
