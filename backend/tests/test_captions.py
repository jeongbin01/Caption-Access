"""Cue splitting from word timestamps (no model needed)."""

from pathlib import Path

from app.ai.captions import CueLimits, split_into_cues
from app.ai.providers import get_provider
from app.ai.providers.base import Segment, Word
from app.core.config import Settings


def words(*items: tuple[float, float, str]) -> tuple[Word, ...]:
    return tuple(Word(s, e, t, 0.9) for s, e, t in items)


def seg(ws: tuple[Word, ...]) -> Segment:
    return Segment(ws[0].start, ws[-1].end, "".join(w.text for w in ws).strip(), words=ws)


def test_one_cue_per_sentence() -> None:
    ws = words((0.0, 0.4, " Hello."), (0.5, 0.9, " How"), (0.9, 1.1, " are"), (1.1, 1.5, " you?"))
    cues = split_into_cues([seg(ws)], CueLimits())
    assert [c.text for c in cues] == ["Hello.", "How are you?"]
    assert (cues[1].start, cues[1].end) == (0.5, 1.5)
    assert cues[0].confidence == 0.9


def test_pause_starts_new_cue() -> None:
    ws = words((0.0, 0.5, " 안녕하세요"), (3.0, 3.6, " 반갑습니다"))
    cues = split_into_cues([seg(ws)], CueLimits.for_language("ko"))
    assert [c.text for c in cues] == ["안녕하세요", "반갑습니다"]


def test_long_run_splits_within_limits() -> None:
    ws = tuple(Word(i * 0.5, i * 0.5 + 0.4, " word", 0.8) for i in range(40))
    limits = CueLimits()
    cues = split_into_cues([seg(ws)], limits)
    assert len(cues) > 1
    for cue in cues:
        assert len(cue.text) <= limits.max_chars
        assert cue.end - cue.start <= limits.max_seconds + 0.5
    # Every word is kept, in order, and cues do not overlap.
    assert sum(len(c.words) for c in cues) == 40
    assert all(a.end <= b.start for a, b in zip(cues, cues[1:], strict=False))


def test_prefers_clause_break() -> None:
    ws = words(
        (0.0, 1.0, " 오늘은 날씨가 좋아서,"),
        (1.0, 2.0, " 공원에 가서"),
        (2.0, 3.0, " 산책을 하고"),
        (3.0, 4.0, " 왔습니다"),
    )
    cues = split_into_cues([seg(ws)], CueLimits(max_chars=30))
    assert cues[0].text.endswith(",")


def test_empty_input_gives_no_cues() -> None:
    assert split_into_cues([], CueLimits()) == []
    assert split_into_cues([Segment(0, 1, "  ")], CueLimits()) == []


def test_whisper_unavailable_without_model(tmp_path: Path) -> None:
    settings = Settings(ai_provider="whisper", ai_model_dir=str(tmp_path), _env_file=None)  # type: ignore[call-arg]
    provider = get_provider(settings)
    assert provider.name == "whisper"
    assert provider.available() is False


def test_none_provider_unavailable() -> None:
    provider = get_provider(Settings(ai_provider="none", _env_file=None))  # type: ignore[call-arg]
    assert provider.available() is False
