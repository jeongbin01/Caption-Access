"""CC caption fusion: speech + speakers + sound events + music -> one reviewable caption proposal.

Input is the raw per-stage cue list the job stores (`payload["cues"]`, see app.services.ai_jobs):
the engine never calls a model, so the same stored result can be fused again at any time and gives
the same output (cue ids are derived from content, not random).

What the engine does:
- normalizes time: one media time axis in seconds rounded to the millisecond, clamped to
  [0, media duration], start < end;
- maps speaker labels (SPEAKER_01 …) to neutral display names ("화자 1" / "Speaker 1"); they only
  separate voices and never say who someone is. Diarization already split cues at speaker changes;
- keeps every event: overlapping speech, effects and music are all kept as separate cues. The
  overlap between speech and a sound/music cue is intentional (it is shown as info, not an error);
- merges repeats of the same effect that follow each other closely and drops exact duplicates;
- shows effects for at least `min_effect_display` and at most `max_effect_display` seconds (the
  detected time stays in `event_start`/`event_end`);
- turns each music segment into marker cues: one "음악이 흐름" cue for short segments, otherwise a start
  cue ("음악 시작" or the instrument, e.g. "피아노 연주") and an end cue ("음악 종료"). No repeated
  "music playing" cues in between;
- sorts stably by (start, kind, end, id).

Scores stay per model (`confidence` + `score_type`): word probability, tagging score and diarization
are different things and are never averaged into one "accuracy".
Quality checks live in app.ai.caption_quality.
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

KINDS = ("dialogue", "effect", "music")
_KIND_ORDER = {k: i for i, k in enumerate(KINDS)}


@dataclass(frozen=True)
class FusionPolicy:
    min_effect_display: float = 1.0  # seconds an effect caption stays on screen at least
    max_effect_display: float = 6.0  # long continuous sounds (rain) are captioned once, not for minutes
    effect_merge_gap: float = 1.0  # same effect again within this gap -> one caption
    music_marker_seconds: float = 2.5  # how long "음악 시작" / "음악 종료" stay on screen
    music_single_below: float = 6.0  # shorter music segments get one "음악이 흐름" cue
    low_speech_score: float = 0.6  # mean word probability below this -> review (same as STEP 01)


DEFAULT_POLICY = FusionPolicy()


def _ms(value: Any) -> int | None:
    try:
        v = float(value)
    except (TypeError, ValueError):
        return None
    if v != v or v in (float("inf"), float("-inf")):  # NaN / inf
        return None
    return round(v * 1000)


def speaker_name(label: str | None, lang: str) -> str | None:
    """SPEAKER_01 -> 화자 1 / Speaker 1. Other labels pass through (max 20 chars, the DB limit)."""
    if not label:
        return None
    if label.startswith("SPEAKER_") and label[8:].isdigit():
        n = int(label[8:])
        return f"화자 {n}" if lang == "ko" else f"Speaker {n}"
    return label[:20]


def display_text(kind: str, text: str, speaker: str | None) -> str:
    """How the cue reads as a closed caption. The stored `text` stays raw (no brackets or labels)."""
    if kind == "dialogue":
        return f"[{speaker}] {text}" if speaker else text
    return f"[{text}]"


def _cue_id(kind: str, start_ms: int, end_ms: int, text: str, speaker: str | None, part: str = "") -> str:
    key = f"{kind}|{start_ms}|{end_ms}|{speaker or ''}|{text}|{part}".encode()
    return "ai-" + hashlib.sha1(key, usedforsecurity=False).hexdigest()[:16]


def _clamp(start_ms: int, end_ms: int, duration_ms: int | None) -> tuple[int, int, bool]:
    s, e = max(0, start_ms), max(0, end_ms)
    if duration_ms is not None:
        s, e = min(s, duration_ms), min(e, duration_ms)
    return s, e, (s, e) != (start_ms, end_ms)


def _base(raw: dict[str, Any], kind: str, start_ms: int, end_ms: int, text: str, lang: str) -> dict[str, Any]:
    return {
        "track_id": None,  # set when the user applies the proposal (STEP 06)
        "start": start_ms / 1000, "end": end_ms / 1000, "start_ms": start_ms, "end_ms": end_ms,
        "kind": kind, "text": text, "speaker": None,
        "confidence": raw.get("confidence"), "source": raw.get("source"), "model": raw.get("model"),
        "model_version": raw.get("model_version"), "language": lang,
    }  # fmt: skip


def fuse(
    raw_cues: Sequence[dict[str, Any]],
    duration: float | None,
    language: str,
    speech_model: str | None = None,
    diarization_model: str | None = None,
    policy: FusionPolicy = DEFAULT_POLICY,
) -> list[dict[str, Any]]:
    """Raw stage cues -> CC caption cues (see module docstring). Pure function."""
    lang = "ko" if language.startswith("ko") else "en"
    duration_ms = _ms(duration) if duration else None
    out: list[dict[str, Any]] = []

    effects: list[tuple[int, int, dict[str, Any]]] = []
    for raw in raw_cues:
        kind = raw.get("kind")
        if kind not in KINDS:
            continue
        start_ms, end_ms = _ms(raw.get("start")), _ms(raw.get("end"))
        text = str(raw.get("text") or "").strip()
        if start_ms is None or end_ms is None:
            start_ms = end_ms = 0  # kept: the quality check reports it as an invalid time
            clamped = False
        else:
            start_ms, end_ms, clamped = _clamp(start_ms, end_ms, duration_ms)
        if kind == "effect":
            effects.append((start_ms, end_ms, {**raw, "_clamped": clamped, "text": text}))
            continue
        if kind == "music":
            out.extend(_music_cues(raw, start_ms, end_ms, text, lang, duration_ms, clamped, policy))
            continue
        cue = _base(raw, "dialogue", start_ms, end_ms, text, lang)
        cue["model"] = cue["model"] or speech_model
        cue["speaker"] = speaker_name(raw.get("speaker"), lang)
        cue["speaker_label"] = raw.get("speaker")
        cue.update(
            score_type="word_probability", speaker_uncertain=bool(raw.get("speaker_uncertain")),
            overlap_speech=bool(raw.get("overlap")), speaker_model=diarization_model if raw.get("speaker") else None,
            clamped=clamped,
            review_reasons=[r for r, on in (
                ("low_score", raw.get("confidence") is not None and raw["confidence"] < policy.low_speech_score),
                ("speaker_uncertain", raw.get("speaker_uncertain")), ("overlapping_speech", raw.get("overlap")),
            ) if on],
        )  # fmt: skip
        cue["id"] = _cue_id("dialogue", start_ms, end_ms, text, cue["speaker"])
        out.append(cue)

    out.extend(_effect_cues(effects, lang, duration_ms, policy))

    # Exact duplicates (same kind, time, text, speaker) collapse to one; the first one wins.
    seen: set[str] = set()
    unique = []
    for cue in out:
        if cue["id"] in seen:
            continue
        seen.add(cue["id"])
        unique.append(cue)
    for cue in unique:
        cue["display_text"] = display_text(cue["kind"], cue["text"], cue["speaker"])
        cue["review_status"] = "needs_review" if cue["review_reasons"] else "auto"
    unique.sort(key=lambda c: (c["start_ms"], _KIND_ORDER[c["kind"]], c["end_ms"], c["id"]))
    return unique


def _effect_cues(
    effects: list[tuple[int, int, dict[str, Any]]], lang: str, duration_ms: int | None, policy: FusionPolicy
) -> list[dict[str, Any]]:
    """Same effect again within `effect_merge_gap` -> one caption; short effects shown for a readable time."""
    gap = round(policy.effect_merge_gap * 1000)
    groups: list[list[tuple[int, int, dict[str, Any]]]] = []
    last: dict[str, list[tuple[int, int, dict[str, Any]]]] = {}
    for item in sorted(effects, key=lambda e: (e[0], e[1])):
        key = item[2].get("sound_key") or item[2]["text"]
        g = last.get(key)
        if g is not None and item[0] - max(e[1] for e in g) <= gap:
            g.append(item)
            continue
        g = [item]
        groups.append(g)
        last[key] = g

    out = []
    for g in groups:
        start_ms, end_ms = g[0][0], max(e[1] for e in g)
        best = max(g, key=lambda e: e[2].get("confidence") or 0)[2]
        shown_end = min(max(end_ms, start_ms + round(policy.min_effect_display * 1000)),
                        start_ms + round(policy.max_effect_display * 1000))  # fmt: skip
        if duration_ms is not None:
            shown_end = min(shown_end, duration_ms)
        cue = _base(best, "effect", start_ms, shown_end, best["text"], lang)
        labels = best.get("labels") or {}
        cue.update(
            text=labels.get(lang) or best["text"], labels=labels, sound_key=best.get("sound_key"),
            source_class=best.get("source_class"), score_type="tagging_score", event_start=start_ms / 1000,
            event_end=end_ms / 1000, merged_events=len(g), clamped=any(e[2]["_clamped"] for e in g),
            review_reasons=["uncertain_sound"] if all(e[2].get("needs_review") for e in g) else [],
        )  # fmt: skip
        cue["id"] = _cue_id("effect", start_ms, shown_end, cue["text"], None)
        out.append(cue)
    return out


def _music_cues(
    raw: dict[str, Any],
    start_ms: int,
    end_ms: int,
    text: str,
    lang: str,
    duration_ms: int | None,
    clamped: bool,
    policy: FusionPolicy,
) -> list[dict[str, Any]]:
    markers = raw.get("markers") or {}
    labels = raw.get("labels") or {}
    segment_id = _cue_id("music", start_ms, end_ms, text, None, "segment")
    common = {
        "music_key": raw.get("music_key"), "source_class": raw.get("source_class"),
        "instrument_class": raw.get("instrument_class"), "instrument_score": raw.get("instrument_score"),
        "background_candidate": bool(raw.get("background_candidate")), "score_type": "tagging_score",
        "segment_id": segment_id, "segment_start": start_ms / 1000, "segment_end": end_ms / 1000, "clamped": clamped,
        "review_reasons": ["uncertain_music"] if raw.get("needs_review") else [],
    }  # fmt: skip
    playing = labels.get(lang) or text
    if end_ms - start_ms < round(policy.music_single_below * 1000):
        parts = [("whole", start_ms, end_ms, playing)]
    else:
        marker = round(policy.music_marker_seconds * 1000)
        # An instrument caption is more informative than "음악 시작"; it opens the segment.
        opening = playing if raw.get("music_key") not in (None, "music") else (markers.get("start") or {}).get(lang)
        closing = (markers.get("end") or {}).get(lang)
        parts = [("start", start_ms, start_ms + marker, opening or playing)]
        if closing:
            parts.append(("end", end_ms - marker, end_ms, closing))
    out = []
    for part, s, e, label in parts:
        cue = _base(raw, "music", s, e, label, lang)
        cue.update(common, marker=part, review_reasons=list(common["review_reasons"]))
        cue["id"] = _cue_id("music", s, e, label, None, segment_id)
        out.append(cue)
    return out
