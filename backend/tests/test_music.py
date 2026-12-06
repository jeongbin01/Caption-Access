"""Window scores -> music segments (no model needed)."""

from pathlib import Path

from app.ai.music import INSTRUMENTS, MusicDetector, music_from_scores
from app.ai.providers import get_music_detector, get_sound_detector, ready_features
from app.ai.providers.base import NotConfiguredProvider
from app.ai.sound_events import Tagging
from app.core.config import Settings

LABELS = ["Speech", "Music", "Piano", "Guitar", "Violin, fiddle", "Drum", "Applause", "Background music", "Singing"]
COL = {n: i for i, n in enumerate(LABELS)}


def rows(*windows: dict[str, float]) -> list[list[float]]:
    out = []
    for w in windows:
        r = [0.0] * len(LABELS)
        for name, score in w.items():
            r[COL[name]] = score
        out.append(r)
    return out


def detect(scores: list[list[float]], duration: float | None = None, **kw: float):  # noqa: ANN201
    return music_from_scores(scores, LABELS, 2.0, 0.5, duration or 1.5 + 0.5 * len(scores), **kw)


def test_continuous_music_is_one_segment_spanning_the_file() -> None:
    seg = detect(rows(*[{"Music": 0.8}] * 13))  # 13 windows of 2 s every 0.5 s -> 8 s file
    assert len(seg) == 1
    m = seg[0]
    assert (m.start, m.end, m.key, m.ko, m.en) == (0.0, 8.0, "music", "음악이 흐름", "Music playing")
    assert m.score == 0.8 and m.peak_score == 0.8 and m.needs_review is False
    assert m.instrument_class is None and m.background_candidate is False and m.source_class == "Music"


def test_no_music_in_silence_speech_or_short_spikes() -> None:
    assert detect(rows(*[{}] * 20)) == []
    assert detect(rows(*[{"Speech": 0.8, "Music": 0.02}] * 20)) == []
    # One loud window (a buzzer) is far below the 3 s minimum.
    assert detect(rows(*[{}] * 8, {"Music": 0.6}, *[{}] * 8)) == []


def test_start_and_end_follow_the_active_windows() -> None:
    seg = detect(rows(*[{}] * 8, *[{"Music": 0.7}] * 12, *[{}] * 8))
    assert len(seg) == 1
    # Window w stands for [w*0.5 + 0.75, w*0.5 + 1.25]: windows 8..19 -> 4.75..10.75.
    assert (seg[0].start, seg[0].end) == (4.75, 10.75)


def test_short_dips_are_bridged_and_long_gaps_split() -> None:
    dip = rows(*[{"Music": 0.7}] * 8, {"Music": 0.1}, {"Music": 0.1}, *[{"Music": 0.7}] * 8)
    assert len(detect(dip)) == 1
    gap = rows(*[{"Music": 0.7}] * 8, *[{}] * 6, *[{"Music": 0.7}] * 8)
    assert [(s.start, s.end) for s in detect(gap)] == [(0.0, 4.75), (7.75, 12.5)]
    assert len(detect(gap, merge_gap=5.0)) == 1


def test_weak_music_is_kept_for_review() -> None:
    seg = detect(rows(*[{"Music": 0.4}] * 10))
    assert len(seg) == 1 and seg[0].needs_review is True
    assert detect(rows(*[{"Music": 0.25}] * 10)) == []


def test_instrument_named_only_when_clearly_dominant() -> None:
    piano = detect(rows(*[{"Music": 0.8, "Piano": 0.6}] * 10))[0]
    assert (piano.key, piano.ko, piano.en, piano.instrument_class) == ("piano", "피아노 연주", "Piano playing", "Piano")
    assert piano.instrument_score == 0.6
    # Too weak, or two families close together: stay generic.
    assert detect(rows(*[{"Music": 0.8, "Piano": 0.3}] * 10))[0].key == "music"
    assert detect(rows(*[{"Music": 0.8, "Piano": 0.6, "Guitar": 0.5}] * 10))[0].key == "music"
    assert detect(rows(*[{"Music": 0.8, "Drum": 0.7}] * 10))[0].ko == "드럼 연주"


def test_music_under_speech_is_a_background_candidate_without_changing_the_caption() -> None:
    seg = detect(rows(*[{"Music": 0.45, "Speech": 0.7}] * 10))[0]
    assert seg.background_candidate is True and seg.key == "music" and seg.needs_review is True


def test_unsupported_classes_are_never_used() -> None:
    # AudioSet's "Background music" and singing scored too low on real recordings: never a caption.
    assert detect(rows(*[{"Background music": 0.9, "Singing": 0.9}] * 10)) == []
    names = {n for i in INSTRUMENTS for n in i.audioset}
    assert not names & {"Background music", "Singing", "Orchestra", "Electronic music", "Music"}


def test_model_without_music_class_gives_nothing() -> None:
    assert music_from_scores([[0.9]] * 10, ["Applause"], 2.0, 0.5, 6.5) == []


def test_bounds_stay_inside_the_media() -> None:
    seg = detect(rows(*[{"Music": 0.9}] * 10), duration=6.0)
    assert 0.0 <= seg[0].start < seg[0].end <= 6.0


class FakeTagger:
    name = "fake"
    model = "fake-model"
    version = "v1"

    def __init__(self, ok: bool = True) -> None:
        self.ok = ok

    def available(self) -> bool:
        return self.ok


def test_detector_reads_an_existing_tagging_and_follows_the_tagger() -> None:
    detector = MusicDetector(FakeTagger(), min_seconds=1.0)  # type: ignore[arg-type]
    tagging = Tagging(rows(*[{"Music": 0.9}] * 4), LABELS, 2.0, 0.5, 3.5)
    assert [s.key for s in detector.segments(tagging)] == ["music"]
    assert (detector.name, detector.model, detector.model_version) == ("fake", "fake-model", "v1")
    assert MusicDetector(FakeTagger(ok=False)).available() is False  # type: ignore[arg-type]


def test_music_feature_follows_the_sound_model(tmp_path: Path) -> None:
    off = Settings(sound_provider="none", ai_model_dir=str(tmp_path), _env_file=None)  # type: ignore[call-arg]
    assert get_music_detector(off).available() is False
    on = Settings(sound_provider="ced-tiny", ai_model_dir=str(tmp_path), _env_file=None)  # type: ignore[call-arg]
    music = get_music_detector(on)
    assert music.tagger is get_sound_detector(on)  # same cached model object: never loaded twice
    assert "music-description" not in ready_features(NotConfiguredProvider(), None, None, music)  # type: ignore[arg-type]
