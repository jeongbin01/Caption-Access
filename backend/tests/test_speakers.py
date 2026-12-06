"""Speaker turns -> cue speakers (no model needed)."""

from app.ai.diarization import SpeakerTurn
from app.ai.providers.base import Segment, Word
from app.ai.speakers import assign_speakers, speaker_labels


def cue(*items: tuple[float, float, str]) -> Segment:
    ws = tuple(Word(s, e, t, 0.9) for s, e, t in items)
    return Segment(ws[0].start, ws[-1].end, "".join(w.text for w in ws).strip(), 0.9, words=ws)


def test_labels_follow_first_appearance() -> None:
    turns = [SpeakerTurn(5, 6, 0), SpeakerTurn(0, 2, 3), SpeakerTurn(3, 4, 0)]
    assert speaker_labels(turns) == {3: "SPEAKER_01", 0: "SPEAKER_02"}


def test_each_cue_gets_its_speaker() -> None:
    cues = [cue((0.0, 0.5, " Hi"), (0.5, 1.0, " Sam.")), cue((2.0, 2.5, " Hello"), (2.5, 3.0, " there."))]
    turns = [SpeakerTurn(0.0, 1.1, 7), SpeakerTurn(1.9, 3.1, 2)]
    out = assign_speakers(cues, turns)
    assert [(c.speaker, c.speaker_uncertain, c.overlap) for c in out] == [
        ("SPEAKER_01", False, False),
        ("SPEAKER_02", False, False),
    ]


def test_cue_spanning_a_speaker_change_is_split() -> None:
    c = cue((0.0, 0.4, " Did"), (0.4, 0.8, " you"), (0.8, 1.2, " finish?"), (1.5, 1.9, " Almost"), (1.9, 2.4, " done."))
    out = assign_speakers([c], [SpeakerTurn(0.0, 1.3, 0), SpeakerTurn(1.4, 2.5, 1)])
    assert [(x.speaker, x.text) for x in out] == [("SPEAKER_01", "Did you finish?"), ("SPEAKER_02", "Almost done.")]


def test_stray_word_is_not_split_off_and_marked_uncertain() -> None:
    c = cue((0.0, 0.5, " This"), (0.5, 1.0, " is"), (1.0, 1.1, " a"), (1.1, 1.6, " test."))
    turns = [SpeakerTurn(0.0, 1.0, 0), SpeakerTurn(1.0, 1.1, 1), SpeakerTurn(1.1, 1.7, 0)]
    out = assign_speakers([c], turns)
    assert len(out) == 1 and out[0].speaker == "SPEAKER_01" and out[0].text == "This is a test."


def test_overlapping_speech_is_flagged_not_dropped() -> None:
    c = cue((0.0, 1.0, " Wait"), (1.0, 2.0, " stop."))
    turns = [SpeakerTurn(0.0, 2.0, 0), SpeakerTurn(0.0, 2.0, 1)]
    out = assign_speakers([c], turns)
    assert len(out) == 1 and out[0].overlap and out[0].speaker_uncertain and out[0].text == "Wait stop."


def test_words_outside_any_turn() -> None:
    near = cue((1.1, 1.5, " Yes."))  # 0.1 s after a turn: snapped, but uncertain
    far = cue((5.0, 5.5, " No."))  # nowhere near a turn: no speaker
    out = assign_speakers([near, far], [SpeakerTurn(0.0, 1.0, 0)])
    assert (out[0].speaker, out[0].speaker_uncertain) == ("SPEAKER_01", True)
    assert (out[1].speaker, out[1].speaker_uncertain) == (None, True)


def test_no_turns_keeps_every_cue() -> None:
    cues = [cue((0.0, 1.0, " One.")), cue((2.0, 3.0, " Two."))]
    out = assign_speakers(cues, [])
    assert [c.text for c in out] == ["One.", "Two."] and all(c.speaker_uncertain for c in out)
