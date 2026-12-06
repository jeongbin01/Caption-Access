"""Pipeline stages and their share of the progress bar (shared by the worker and the API).

Progress is always reported by the stage doing the work (decoding position, windows scored …),
never by a timer. Because each stage reports inside its own range, the API can say which stage a
running job is in from its progress alone.
"""

# Share of the progress bar: extraction, the AI stages, then caption fusion + quality check, then saving.
EXTRACT_DONE = 0.10
STAGES_DONE = 0.95
CAPTIONS_DONE = 0.98
# Relative cost of each stage (measured on CPU: Whisper ≫ diarization ≫ sound tagging). Sound and music
# share one tagging run, so together they cost about the same as either alone.
STAGE_WEIGHTS = {"transcription": 6.0, "diarization": 2.0, "sound-description": 0.5, "music-description": 0.5}
TAGGING_STAGES = ("sound-description", "music-description")


def stage_plan(features: list[str]) -> dict[str, tuple[float, float]]:
    """Progress range per requested stage, in pipeline order, between extraction and fusion."""
    order = [f for f in STAGE_WEIGHTS if f in features]
    total = sum(STAGE_WEIGHTS[f] for f in order) or 1.0
    plan, at = {}, EXTRACT_DONE
    for f in order:
        end = at + (STAGES_DONE - EXTRACT_DONE) * STAGE_WEIGHTS[f] / total
        plan[f] = (at, end)
        at = end
    return plan


def current_stage(status: str, features: list[str], progress: float | None) -> str | None:
    """preparing | extracting | <feature> | captions | saving while processing; None otherwise.

    Sound and music share one tagging run that reports across both ranges, so such a job shows
    "sound-description" for the first half of that run and "music-description" for the second."""
    if status != "processing":
        return None
    if progress is None or progress < 0.02:
        return "preparing"
    if progress < EXTRACT_DONE:
        return "extracting"
    for name, (_, end) in stage_plan(features).items():
        if progress < end - 1e-9:
            return name
    return "captions" if progress < CAPTIONS_DONE else "saving"
