"""Window scores -> sound-event captions (no model needed)."""

from pathlib import Path

from app.ai.providers import get_sound_detector, ready_features
from app.ai.providers.base import NotConfiguredProvider
from app.ai.sound_events import SOUND_CLASSES, active_classes, events_from_scores
from app.core.config import Settings

LABELS = ["Speech", "Applause", "Clapping", "Rain", "Music", "Door", "Sneeze"]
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
    return events_from_scores(scores, LABELS, 2.0, 0.5, duration or 2.0 + 0.5 * len(scores), **kw)


def test_only_classes_present_in_the_model_are_active() -> None:
    keys = {cls.key for cls, _ in active_classes(LABELS)}
    assert keys == {"applause", "rain", "door", "sneeze"}
    # Speech and music are never mapped to sound captions.
    mapped = {n for c in SOUND_CLASSES for n in c.audioset}
    assert not mapped & {"Speech", "Music", "Singing", "Silence"}


def test_consecutive_windows_merge_into_one_event_with_best_score() -> None:
    ev = detect(rows({"Applause": 0.5}, {"Clapping": 0.9}, {"Applause": 0.6}, {}, {}, {}, {}, {}))
    assert len(ev) == 1
    e = ev[0]
    assert (e.key, e.ko, e.en, e.source_class, e.score) == ("applause", "박수 소리", "applause", "Clapping", 0.9)
    assert e.start == 0.0 and e.end == 2.25 and e.needs_review is False


def test_weak_scores_are_kept_for_review_and_below_threshold_dropped() -> None:
    ev = detect(rows({"Door": 0.3}, {}, {}, {}, {}, {}, {"Door": 0.1}))
    assert [(e.key, e.needs_review) for e in ev] == [("door", True)]


def test_gap_splits_events_and_continuous_sounds_need_minimum_length() -> None:
    gap = rows({"Applause": 0.8}, {}, {}, {}, {}, {}, {"Applause": 0.8})
    assert len(detect(gap)) == 2
    # A single 0.5 s window of rain is too short for a continuous-sound caption (min 2 s).
    assert detect(rows({}, {}, {"Rain": 0.9}, {}, {})) == []
    assert [e.key for e in detect(rows(*[{"Rain": 0.9}] * 6))] == ["rain"]


def test_several_sounds_at_once_are_all_kept_in_time_order() -> None:
    ev = detect(rows({"Rain": 0.7, "Sneeze": 0.6}, *[{"Rain": 0.7}] * 5))
    assert [e.key for e in ev] == ["rain", "sneeze"]


def test_nothing_is_produced_from_silence_or_speech() -> None:
    assert detect(rows(*[{"Speech": 0.99}] * 8)) == []
    assert detect([]) == []


def test_thresholds_are_configurable() -> None:
    scores = rows({"Door": 0.3}, {}, {}, {}, {})
    assert detect(scores, threshold=0.5) == []
    assert detect(scores, threshold=0.2, review_below=0.25)[0].needs_review is False


def test_sound_detector_unavailable_without_model(tmp_path: Path) -> None:
    settings = Settings(sound_provider="ced-tiny", ai_model_dir=str(tmp_path), _env_file=None)  # type: ignore[call-arg]
    sound = get_sound_detector(settings)
    assert sound.available() is False
    assert "sound-description" not in ready_features(NotConfiguredProvider(), sound, sound)  # type: ignore[arg-type]
