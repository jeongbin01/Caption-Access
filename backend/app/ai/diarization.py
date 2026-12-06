"""Speaker diarization: who spoke when, within one file.

Only distinguishes voices inside the same recording (SPEAKER_01, SPEAKER_02 …). It never guesses
identity, name, gender or anything else about a person.

Provider: sherpa-onnx offline diarization = pyannote segmentation-3.0 (ONNX, MIT) for speech /
speaker-change regions + a speaker-embedding model + clustering (speaker count estimated
automatically unless DIARIZATION_NUM_SPEAKERS is set). Runs on CPU inside the worker.

Runs in a child process (`python -m app.ai.diarization`): sherpa-onnx ignores its progress callback's
"stop" answer and has no callback at all during segmentation, so in-process diarization could not be
canceled or timed out until it finished (measured: 144 s on 5 minutes of audio; ~15 min on 60).
The worker kills the child as soon as the job is canceled or over its time limit.

Model files live in the model cache volume and are downloaded once (`python -m app.ai.models
download`); a provider whose files are missing reports itself unavailable.
"""

import json
import logging
import queue
import subprocess
import sys
import threading
import time
import wave
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from app.ai.providers.base import JobCanceledError, ProgressCallback, ProviderError

logger = logging.getLogger("app.ai")


@dataclass(frozen=True)
class EmbeddingModel:
    key: str
    filename: str
    url: str
    license: str
    # False: license unclear or not cleared for commercial use -> never the default, test only.
    production_ok: bool


_RELEASE = "https://github.com/k2-fsa/sherpa-onnx/releases/download"
EMBEDDING_MODELS = {
    m.key: m
    for m in (
        EmbeddingModel(
            "3dspeaker-eres2net-base",
            "3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx",
            f"{_RELEASE}/speaker-recongition-models/3dspeaker_speech_eres2net_base_sv_zh-cn_3dspeaker_16k.onnx",
            "Apache-2.0 (ModelScope iic/speech_eres2net_base_sv_zh-cn_3dspeaker_16k)",
            True,
        ),
        EmbeddingModel(
            "wespeaker-resnet34",
            "wespeaker_en_voxceleb_resnet34_LM.onnx",
            f"{_RELEASE}/speaker-recongition-models/wespeaker_en_voxceleb_resnet34_LM.onnx",
            "Follows the VoxCeleb dataset terms (CC BY 4.0, 'for research purposes'): unclear for commercial use",
            False,
        ),
    )
}
SEGMENTATION_URL = f"{_RELEASE}/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2"
SEGMENTATION_DIR = "sherpa-onnx-pyannote-segmentation-3-0"


@dataclass(frozen=True)
class SpeakerTurn:
    start: float  # seconds
    end: float
    speaker: int  # cluster index from the model (0-based, arbitrary order)


class DiarizationFailedError(ProviderError):
    code = "diarization_failed"
    message = "화자를 구분하지 못했어요. 음성 자막은 그대로 남겨 두었어요."


class DiarizationProvider(Protocol):
    name: str
    model: str

    def available(self) -> bool: ...

    def diarize(self, audio: Path, on_progress: ProgressCallback) -> list[SpeakerTurn]:
        """`audio` is mono 16 kHz 16-bit WAV (from app.ai.audio)."""
        ...


class NoDiarization:
    name = "none"
    model = "none"

    def available(self) -> bool:
        return False

    def diarize(self, audio: Path, on_progress: ProgressCallback) -> list[SpeakerTurn]:  # noqa: ARG002
        raise DiarizationFailedError()


def segmentation_path(model_dir: Path) -> Path:
    return model_dir / "diarization" / SEGMENTATION_DIR / "model.onnx"


def embedding_path(model_dir: Path, key: str) -> Path:
    return model_dir / "diarization" / EMBEDDING_MODELS[key].filename


def read_wav(path: Path) -> tuple["object", int]:
    """float32 samples in [-1, 1] and the sample rate."""
    import numpy as np

    with wave.open(str(path), "rb") as w:
        if w.getsampwidth() != 2 or w.getnchannels() != 1:
            raise DiarizationFailedError()
        rate = w.getframerate()
        data = w.readframes(w.getnframes())
    return np.frombuffer(data, dtype=np.int16).astype(np.float32) / 32768.0, rate


_engines: dict[tuple, object] = {}
_lock = threading.Lock()


class SherpaDiarizationProvider:
    name = "sherpa-onnx"

    def __init__(self, model_dir: Path, embedding: str, threshold: float, num_speakers: int, num_threads: int) -> None:
        self._model_dir = model_dir
        self._embedding = embedding
        self._threshold = threshold
        self._num_speakers = num_speakers
        self._num_threads = num_threads
        self.model = f"pyannote-segmentation-3.0+{embedding}"
        self._checked_at = 0.0
        self._available = False

    def available(self) -> bool:
        now = time.monotonic()
        if now - self._checked_at > 30:
            try:
                import sherpa_onnx  # noqa: F401
            except ImportError:
                self._available = False
            else:
                self._available = (
                    segmentation_path(self._model_dir).is_file()
                    and embedding_path(self._model_dir, self._embedding).is_file()
                )
            self._checked_at = now
        return self._available

    def _engine(self) -> object:
        key = (self._embedding, self._threshold, self._num_speakers, self._num_threads)
        with _lock:
            if key not in _engines:
                if not self.available():
                    raise DiarizationFailedError()
                import sherpa_onnx

                config = sherpa_onnx.OfflineSpeakerDiarizationConfig(
                    segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
                        pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(
                            model=str(segmentation_path(self._model_dir))
                        ),
                        num_threads=self._num_threads,
                    ),
                    embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(
                        model=str(embedding_path(self._model_dir, self._embedding)), num_threads=self._num_threads
                    ),
                    clustering=sherpa_onnx.FastClusteringConfig(
                        num_clusters=self._num_speakers, threshold=self._threshold
                    ),
                    min_duration_on=0.3,
                    min_duration_off=0.5,
                )
                if not config.validate():
                    logger.error("Invalid sherpa-onnx diarization config")
                    raise DiarizationFailedError()
                started = time.monotonic()
                _engines[key] = sherpa_onnx.OfflineSpeakerDiarization(config)
                logger.info("Loaded diarization %s in %.1fs", self.model, time.monotonic() - started)
            return _engines[key]

    def diarize(self, audio: Path, on_progress: ProgressCallback) -> list[SpeakerTurn]:
        """Runs `diarize_here` in a child process that is killed when on_progress raises (cancel, timeout)."""
        if not self.available():
            raise DiarizationFailedError()
        cmd = [sys.executable, "-m", "app.ai.diarization", str(self._model_dir), self._embedding, str(self._threshold),
               str(self._num_speakers), str(self._num_threads), str(audio)]  # fmt: skip
        proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, text=True)  # noqa: S603 - fixed argv, server paths
        lines: queue.Queue[str | None] = queue.Queue()

        def pump() -> None:
            assert proc.stdout is not None  # noqa: S101
            for line in proc.stdout:
                lines.put(line)
            lines.put(None)

        threading.Thread(target=pump, daemon=True).start()
        done, last, turns = False, 0.0, None
        try:
            while not done:
                try:  # wake at least every second: the cancel/timeout check must not wait for the model
                    line = lines.get(timeout=1.0)
                except queue.Empty:
                    line = ""
                if line is None:
                    done = True
                elif line:
                    msg = json.loads(line)
                    if "p" in msg:
                        last = float(msg["p"])
                    elif "turns" in msg:
                        turns = msg["turns"]
                on_progress(last)
            if proc.wait() != 0 or turns is None:
                logger.error("Diarization process failed (exit %s)", proc.returncode)
                raise DiarizationFailedError()
        finally:
            if proc.poll() is None:  # canceled / timed out / error: stop the model right away
                proc.kill()
                proc.wait()
        on_progress(1.0)
        return [SpeakerTurn(float(a), float(b), int(k)) for a, b, k in turns]

    def diarize_here(self, audio: Path, on_progress: ProgressCallback) -> list[SpeakerTurn]:
        """In this process (the child's side). Not cancelable mid-way: see the module docstring."""
        engine = self._engine()
        samples, rate = read_wav(audio)
        if rate != engine.sample_rate:  # type: ignore[attr-defined]
            raise DiarizationFailedError()
        canceled: list[BaseException] = []

        # Called from native code: never let an exception cross it; ask it to stop instead.
        def callback(done: int, total: int) -> int:
            try:
                on_progress(done / total if total else 1.0)
            except (JobCanceledError, ProviderError) as exc:
                canceled.append(exc)
                return 1
            return 0

        try:
            result = engine.process(samples, callback=callback).sort_by_start_time()  # type: ignore[attr-defined]
        except Exception as exc:
            if canceled:
                raise canceled[0] from None
            logger.error("Diarization failed: %s", type(exc).__name__)
            raise DiarizationFailedError() from exc
        if canceled:
            raise canceled[0]
        on_progress(1.0)
        return [SpeakerTurn(round(float(r.start), 3), round(float(r.end), 3), int(r.speaker)) for r in result]


def _child_main(argv: list[str]) -> int:
    """`python -m app.ai.diarization MODEL_DIR EMBEDDING THRESHOLD NUM_SPEAKERS THREADS WAV`.

    Writes JSON lines to stdout: {"p": progress} ... then {"turns": [[start, end, speaker], ...]}."""
    model_dir, embedding, threshold, num_speakers, threads, wav = argv
    provider = SherpaDiarizationProvider(Path(model_dir), embedding, float(threshold), int(num_speakers), int(threads))
    last = [-1.0]

    def progress(value: float) -> None:
        if value - last[0] >= 0.01 or value >= 1.0:
            last[0] = value
            print(json.dumps({"p": round(value, 4)}), flush=True)

    try:
        turns = provider.diarize_here(Path(wav), progress)
    except ProviderError:
        return 2
    print(json.dumps({"turns": [[t.start, t.end, t.speaker] for t in turns]}), flush=True)
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="[diarization] %(levelname)s %(message)s")
    sys.exit(_child_main(sys.argv[1:]))
