"""CC caption fusion + quality checks + stage reporting (pure functions, no model or DB)."""

import copy

from app.ai import caption_quality, fusion
from app.ai.stages import current_stage, stage_plan
from app.services.ai_jobs import build_captions, outcome

KO = caption_quality.DEFAULT_LIMITS["ko"]
MARKERS = {"start": {"ko": "음악 시작", "en": "Music starts"}, "end": {"ko": "음악 종료", "en": "Music ends"}}


def speech(start: float, end: float, text: str, speaker: str | None = None, conf: float = 0.9, **kw: object) -> dict:
    return {"start": start, "end": end, "kind": "dialogue", "text": text, "confidence": conf, "speaker": speaker,
            "source": "speech", **kw}  # fmt: skip


def effect(start: float, end: float, key: str = "applause", ko: str = "박수 소리", score: float = 0.8) -> dict:
    return {"start": start, "end": end, "kind": "effect", "text": ko, "labels": {"ko": ko, "en": key},
            "sound_key": key, "confidence": score, "needs_review": score < 0.45, "source": "sound-event",
            "model": "ced-tiny-int8"}  # fmt: skip


def music(start: float, end: float, key: str = "music", ko: str = "음악이 흐름", **kw: object) -> dict:
    return {"start": start, "end": end, "kind": "music", "text": ko, "labels": {"ko": ko, "en": "Music playing"},
            "markers": MARKERS, "music_key": key, "confidence": 0.8, "needs_review": False,
            "source": "music-detection", "model": "ced-tiny-int8", "model_version": "2024-04-19", **kw}  # fmt: skip


def test_all_kinds_are_kept_in_time_order_with_cc_display_text() -> None:
    raw = [
        speech(0.0, 2.0, "안녕하세요.", "SPEAKER_01"),
        speech(2.5, 4.5, "만나서 반갑습니다.", "SPEAKER_02"),
        effect(1.0, 3.0),
        music(0.0, 20.0),
    ]
    cues = fusion.fuse(raw, 20.0, "ko")
    shown = [(c["start"], c["kind"], c["display_text"]) for c in cues]
    assert shown == [
        (0.0, "dialogue", "[화자 1] 안녕하세요."),
        (0.0, "music", "[음악 시작]"),
        (1.0, "effect", "[박수 소리]"),
        (2.5, "dialogue", "[화자 2] 만나서 반갑습니다."),
        (17.5, "music", "[음악 종료]"),
    ]
    # Raw text stays free of brackets and labels (caption_cues.text rule); speakers are neutral names.
    assert (
        cues[0]["text"] == "안녕하세요." and cues[0]["speaker"] == "화자 1" and cues[0]["speaker_label"] == "SPEAKER_01"
    )
    assert {c["track_id"] for c in cues} == {None}


def test_english_labels_and_speaker_names() -> None:
    cues = fusion.fuse([speech(0, 2, "Hello.", "SPEAKER_03"), effect(3, 4)], 5.0, "en")
    assert [c["display_text"] for c in cues] == ["[Speaker 3] Hello.", "[applause]"]


def test_fusing_twice_gives_identical_ids_and_no_duplicates() -> None:
    raw = [speech(0, 2, "안녕"), effect(1, 2), music(3, 15)]
    first, again = fusion.fuse(raw, 15.0, "ko"), fusion.fuse(copy.deepcopy(raw), 15.0, "ko")
    assert [c["id"] for c in first] == [c["id"] for c in again]
    # The same event twice in the input becomes one caption.
    doubled = fusion.fuse(raw + copy.deepcopy(raw), 15.0, "ko")
    assert [c["id"] for c in doubled] == [c["id"] for c in first]


def test_times_are_clamped_to_the_media_and_never_negative() -> None:
    cues = fusion.fuse([speech(-0.5, 1.0, "앞"), speech(9.0, 12.0, "뒤")], 10.0, "ko")
    assert [(c["start"], c["end"], c["clamped"]) for c in cues] == [(0.0, 1.0, True), (9.0, 10.0, True)]
    assert all(0 <= c["start_ms"] < c["end_ms"] <= 10_000 for c in cues)


def test_short_effect_is_kept_and_shown_long_enough_long_one_is_capped() -> None:
    cough, rain = fusion.fuse([effect(2.0, 2.3, "cough", "기침 소리"), effect(5.0, 20.0, "rain", "빗소리")], 30.0, "ko")
    assert (cough["start"], cough["end"], cough["event_start"], cough["event_end"]) == (2.0, 3.0, 2.0, 2.3)
    assert (rain["start"], rain["end"], rain["event_end"]) == (5.0, 11.0, 20.0)


def test_repeated_effect_is_merged_but_different_effects_are_not() -> None:
    cues = fusion.fuse([effect(1, 2), effect(2.5, 3.5), effect(9, 10), effect(1.5, 2, "door", "문 소리")], 12.0, "ko")
    applause = [c for c in cues if c["sound_key"] == "applause"]
    assert [(c["start"], c["end"], c["merged_events"]) for c in applause] == [(1.0, 3.5, 2), (9.0, 10.0, 1)]
    assert any(c["sound_key"] == "door" for c in cues)


def test_music_markers_short_segment_and_instrument() -> None:
    short = fusion.fuse([music(2, 6)], 10.0, "ko")
    assert [(c["display_text"], c["marker"]) for c in short] == [("[음악이 흐름]", "whole")]
    piano = fusion.fuse([music(0, 30, "piano", "피아노 연주")], 30.0, "ko")
    assert [c["display_text"] for c in piano] == ["[피아노 연주]", "[음악 종료]"]
    assert len({c["segment_id"] for c in piano}) == 1 and piano[1]["end"] == 30.0


def test_scores_are_never_mixed_and_review_reasons_are_kept_per_cue() -> None:
    raw = [
        speech(0, 2, "음", conf=0.4),
        speech(2, 4, "네", "SPEAKER_01", speaker_uncertain=True),
        effect(5, 6, score=0.3),
        music(0, 10, needs_review=True),
    ]
    cues = {c["text"]: c for c in fusion.fuse(raw, 10.0, "ko")}
    assert cues["음"]["review_reasons"] == ["low_score"] and cues["음"]["score_type"] == "word_probability"
    assert cues["네"]["review_reasons"] == ["speaker_uncertain"] and cues["네"]["confidence"] == 0.9
    assert (
        cues["박수 소리"]["review_reasons"] == ["uncertain_sound"]
        and cues["박수 소리"]["score_type"] == "tagging_score"
    )
    assert cues["음악 시작"]["review_status"] == "needs_review"


def test_nothing_is_invented_from_empty_input() -> None:
    assert fusion.fuse([], 10.0, "ko") == []
    result = build_captions([], 10.0, "ko", {"sound-description": {"status": "ok"}})
    assert result["captions"] == [] and result["summary"]["total"] == 0
    assert outcome({"sound-description": {"status": "ok"}}, 0) == "empty"


# --- quality ---
def issues(cues: list[dict], code: str) -> list[str]:
    return [c["text"] for c in cues if any(i["code"] == code for i in c["issues"])]


def test_quality_levels_errors_warnings_review_info() -> None:
    raw = [
        speech(0.0, 0.4, "짧"),  # too short
        speech(1.0, 1.8, "아주 빠르게 지나가는 긴 대사입니다"),  # reading speed
        speech(2.0, 10.0, "길게"),  # too long
        speech(11.0, 12.0, "   "),  # empty -> error
        effect(1.2, 2.5),  # overlaps speech on purpose -> info
        music(13.0, 15.0, needs_review=True),  # uncertain music -> review
    ]
    cues = fusion.fuse(raw, 20.0, "ko")
    summary = caption_quality.check(cues, 20.0, KO)
    assert issues(cues, "too_short") == ["짧"]
    assert issues(cues, "reading_speed") == ["아주 빠르게 지나가는 긴 대사입니다"]
    assert issues(cues, "too_long") == ["길게"]
    assert issues(cues, "empty") == [""] and summary["cues_with_errors"] == 1
    assert issues(cues, "overlap_intentional") == ["박수 소리"]
    assert issues(cues, "uncertain_music") == ["음악이 흐름"]
    sev = {i["code"]: i["severity"] for c in cues for i in c["issues"]}
    assert sev["empty"] == "error" and sev["too_short"] == "warning" and sev["uncertain_music"] == "review"
    assert sev["overlap_intentional"] == "info"
    assert summary["counts"]["error"] == 1 and summary["limits"]["max_cps"] == 12.0


def test_speech_overlap_same_speaker_is_a_warning_other_speaker_is_info() -> None:
    same = fusion.fuse([speech(0, 3, "가", "SPEAKER_01"), speech(2, 4, "나", "SPEAKER_01")], 5.0, "ko")
    caption_quality.check(same, 5.0, KO)
    assert issues(same, "overlap") == ["나"]
    other = fusion.fuse([speech(0, 3, "가", "SPEAKER_01"), speech(2, 4, "나", "SPEAKER_02", overlap=True)], 5.0, "ko")
    caption_quality.check(other, 5.0, KO)
    assert issues(other, "overlap") == [] and issues(other, "speech_overlap_speakers") == ["나"]


def test_speaker_missing_only_when_diarization_ran_and_duplicates_flagged() -> None:
    cues = fusion.fuse([speech(0, 2, "네"), speech(2.5, 4, "네")], 5.0, "ko")
    caption_quality.check(cues, 5.0, KO, diarization_ok=True)
    assert len(issues(cues, "speaker_missing")) == 2 and len(issues(cues, "duplicate")) == 1
    caption_quality.check(cues, 5.0, KO, diarization_ok=False)
    assert issues(cues, "speaker_missing") == []


def test_reading_speed_limit_is_per_language() -> None:
    line = "This line is read at about fifteen chars"  # 34 chars without spaces over 2.2 s ≈ 15.5 cps
    en = fusion.fuse([speech(0, 2.2, line)], 5.0, "en")
    caption_quality.check(en, 5.0, caption_quality.DEFAULT_LIMITS["en"])
    assert issues(en, "reading_speed") == []
    caption_quality.check(en, 5.0, KO)
    assert issues(en, "reading_speed") == [line]


def test_fusion_failure_keeps_stage_results() -> None:
    broken = [None]  # not a cue dict: fusion fails
    result = build_captions(broken, 5.0, "ko", {})  # type: ignore[list-item]
    assert result["stage"]["status"] == "failed" and result["stage"]["error_code"] == "caption_fusion_failed"
    assert result["captions"] == [] and result["summary"] is None


def test_outcome() -> None:
    assert outcome({"transcription": {"status": "ok"}, "captions": {"status": "ok"}}, 3) == "complete"
    assert outcome({"transcription": {"status": "ok"}, "diarization": {"status": "failed"}}, 3) == "partial"


# --- stages ---
def test_current_stage_follows_real_progress() -> None:
    feats = ["transcription", "diarization", "sound-description", "music-description"]
    plan = stage_plan(feats)
    assert current_stage("queued", feats, None) is None
    assert current_stage("processing", feats, None) == "preparing"
    assert current_stage("processing", feats, 0.05) == "extracting"
    for name, (start, end) in plan.items():
        assert current_stage("processing", feats, (start + end) / 2) == name
    assert current_stage("processing", feats, 0.96) == "captions"
    assert current_stage("processing", feats, 0.99) == "saving"
    assert current_stage("needs-review", feats, 1.0) is None
