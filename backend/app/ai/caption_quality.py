"""Quality checks for fused CC captions (same rules as the studio, lib/studio/quality.ts).

Three levels, kept apart:
- error: the cue cannot be used as is (empty text, invalid or reversed time). Blocks applying it.
- warning: readable but outside caption guidance (too short/long, reading speed, too many
  characters, two speech cues on top of each other, duplicates, speech without a speaker after
  diarization ran).
- review: the AI was unsure (low model score, uncertain speaker, uncertain sound or music).
`info` notes things that are fine on purpose: a speech cue overlapping a sound or music cue, or a
time that was clamped to the media length.

Reading speed counts characters per second without whitespace and punctuation, like the studio.
Limits are per language and configurable (Settings.caption_*).
"""

import re
from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import accumulate
from typing import Any

_PUNCT = re.compile(r"[\s.,!?…~'\"“”‘’()\[\]-]")


@dataclass(frozen=True)
class QualityLimits:
    min_duration: float = 0.7
    max_duration: float = 7.0
    max_cps: float = 12.0
    max_chars: int = 32  # per cue (two lines)


# Korean ~12 chars/s and 16 chars/line (studio guidance); English ~17 chars/s and 42 chars/line.
DEFAULT_LIMITS = {"ko": QualityLimits(), "en": QualityLimits(max_cps=17.0, max_chars=84)}

REVIEW_MESSAGES = {
    "low_score": "음성 인식 점수가 낮아요.",
    "speaker_uncertain": "화자를 확실히 구분하지 못했어요.",
    "overlapping_speech": "다른 화자와 동시에 말하는 구간이에요.",
    "uncertain_sound": "효과음 점수가 낮아요.",
    "uncertain_music": "음악인지 확실하지 않아요.",
}


def _chars(text: str) -> int:
    return len(_PUNCT.sub("", text))


def _issue(code: str, severity: str, message: str) -> dict[str, str]:
    return {"code": code, "severity": severity, "message": message}


def check(
    cues: Sequence[dict[str, Any]],
    duration: float | None,
    limits: QualityLimits,
    diarization_ok: bool = False,
) -> dict[str, Any]:
    """Adds `issues` to each cue (in place) and returns the summary. Cues must be sorted by start."""
    counts = {"error": 0, "warning": 0, "review": 0, "info": 0}
    codes: dict[str, int] = {}
    last_dialogue: dict[str, Any] | None = None
    seen: dict[tuple, float] = {}
    # Speech intervals sorted by start + running max of their ends: "does any speech overlap [s, e)?"
    speech = sorted((c["start"], c["end"]) for c in cues if c["kind"] == "dialogue")
    speech_starts = [a for a, _ in speech]
    speech_max_end = list(accumulate((b for _, b in speech), max))
    for cue in cues:
        issues: list[dict[str, str]] = []
        start, end, text, kind = cue["start"], cue["end"], (cue.get("text") or "").strip(), cue["kind"]
        length = end - start
        if not text:
            issues.append(_issue("empty", "error", "내용이 비어 있어요."))
        if start < 0 or end <= start or (duration is not None and end > duration + 0.001):
            issues.append(_issue("invalid_time", "error", "시작·종료 시간이 올바르지 않아요."))
        elif length < limits.min_duration:
            issues.append(_issue("too_short", "warning",
                                 f"표시 시간이 {length:.1f}초로 너무 짧아요 (권장 {limits.min_duration}초 이상)."))  # fmt: skip
        if length > limits.max_duration:
            issues.append(_issue("too_long", "warning", f"한 번에 {length:.1f}초 동안 표시돼요. 나누는 것을 권장해요."))
        if kind == "dialogue" and text and length > 0:
            cps = _chars(text) / length
            if cps > limits.max_cps:
                issues.append(_issue("reading_speed", "warning",
                                     f"읽기 속도가 초당 {cps:.1f}자로 빨라요 (권장 {limits.max_cps:g}자 이하)."))  # fmt: skip
            if _chars(text) > limits.max_chars:
                issues.append(
                    _issue("too_many_chars", "warning", f"글자 수가 많아요 (권장 {limits.max_chars}자 이하).")
                )
            if diarization_ok and not cue.get("speaker"):
                issues.append(_issue("speaker_missing", "warning", "화자 정보가 없어요."))
            if last_dialogue is not None and last_dialogue["end"] > start + 0.001:
                if cue.get("overlap_speech") or cue.get("speaker") != last_dialogue.get("speaker"):
                    issues.append(_issue("speech_overlap_speakers", "info", "다른 화자의 자막과 시간이 겹쳐요."))
                else:
                    issues.append(_issue("overlap", "warning", "같은 줄의 이전 자막과 시간이 겹쳐요."))
            if last_dialogue is None or end > last_dialogue["end"]:
                last_dialogue = cue
        key = (kind, text, cue.get("speaker"))
        prev_end = seen.get(key)
        if text and prev_end is not None and start - prev_end < 1.0:
            issues.append(_issue("duplicate", "warning", "바로 앞에 같은 내용의 자막이 있어요."))
        seen[key] = end
        n = bisect_left(speech_starts, end)
        if kind != "dialogue" and n and speech_max_end[n - 1] > start:
            issues.append(_issue("overlap_intentional", "info", "대사와 함께 표시되는 소리 정보예요."))
        if cue.get("clamped"):
            issues.append(_issue("clamped", "info", "미디어 길이에 맞춰 시간을 조정했어요."))
        for reason in cue.get("review_reasons", []):
            issues.append(_issue(reason, "review", REVIEW_MESSAGES.get(reason, "검토가 필요해요.")))
        cue["issues"] = issues
        for i in issues:
            counts[i["severity"]] += 1
            codes[i["code"]] = codes.get(i["code"], 0) + 1
    return {
        "limits": {"min_duration": limits.min_duration, "max_duration": limits.max_duration,
                   "max_cps": limits.max_cps, "max_chars": limits.max_chars},
        "counts": counts, "codes": dict(sorted(codes.items())),
        "cues_with_errors": sum(any(i["severity"] == "error" for i in c["issues"]) for c in cues),
        "cues_for_review": sum(c.get("review_status") == "needs_review" for c in cues),
    }  # fmt: skip
