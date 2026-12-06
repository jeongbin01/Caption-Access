"""Diarization runs in a child process so a cancel or timeout stops it right away.

sherpa-onnx ignores its progress callback's "stop" answer (and is silent during segmentation), so
these use the real model; skipped where the model files are not installed.
"""

import os
import subprocess
import time
from pathlib import Path

import pytest

from app.ai.diarization import SherpaDiarizationProvider
from app.ai.providers.base import JobCanceledError
from app.core.config import get_settings


def _provider() -> SherpaDiarizationProvider:
    s = get_settings()
    return SherpaDiarizationProvider(Path(s.ai_model_dir), s.diarization_embedding, s.diarization_threshold,
                                     s.diarization_num_speakers, s.diarization_threads)  # fmt: skip


pytestmark = pytest.mark.skipif(not _provider().available(), reason="diarization model not installed")


@pytest.fixture(scope="module")
def wav(tmp_path_factory: pytest.TempPathFactory) -> Path:
    out = tmp_path_factory.mktemp("diar") / "speechlike.wav"
    # 90 s of amplitude-modulated noise: enough work that the model is still running when canceled.
    subprocess.run(  # noqa: S603
        ["ffmpeg", "-nostdin", "-loglevel", "error", "-y", "-f", "lavfi", "-i",  # noqa: S607
         "anoisesrc=d=90:c=pink:a=0.3,volume='0.5+0.5*sin(2*PI*3*t)':eval=frame", "-ac", "1", "-ar", "16000",
         "-c:a", "pcm_s16le", str(out)],
        check=True,
    )  # fmt: skip
    return out


def _children() -> int:
    marker = "-m app.ai." + "diarization"
    n = 0
    for pid in filter(str.isdigit, os.listdir("/proc")):
        try:
            n += marker in Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode(errors="replace")
        except OSError:
            continue
    return n


def test_child_process_gives_the_in_process_result(wav: Path) -> None:
    p = _provider()
    seen: list[float] = []
    assert p.diarize(wav, seen.append) == p.diarize_here(wav, lambda _v: None)
    assert seen == sorted(seen) and seen[-1] == 1.0


@pytest.mark.parametrize("after", [0.5, 3.0])
def test_cancel_stops_the_model_at_once(wav: Path, after: float) -> None:
    start = time.monotonic()
    raised: list[float] = []

    def progress(_value: float) -> None:
        if time.monotonic() - start > after:
            raised.append(time.monotonic())
            raise JobCanceledError()

    with pytest.raises(JobCanceledError):
        _provider().diarize(wav, progress)
    assert time.monotonic() - raised[0] < 1.0
    assert _children() == 0


def test_job_time_limit_stops_the_model_at_once(wav: Path) -> None:
    from app.workers.ai_tasks import JobTimeoutError  # what run_job's progress raises past the deadline

    deadline = time.monotonic() + 2.0
    raised: list[float] = []

    def progress(_value: float) -> None:
        if time.monotonic() > deadline:
            raised.append(time.monotonic())
            raise JobTimeoutError()

    with pytest.raises(JobTimeoutError):
        _provider().diarize(wav, progress)
    assert time.monotonic() - raised[0] < 1.0
    assert _children() == 0
