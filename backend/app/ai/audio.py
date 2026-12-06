"""Audio preparation with FFmpeg: any supported audio/video file -> mono 16 kHz 16-bit WAV.

The video stream is dropped (`-vn`): only sound is passed to speech recognition.
Arguments are a fixed list (no shell), input paths are server-generated temp files.

Uploads are untrusted. FFmpeg would otherwise guess the container from the content, and a file
whose first bytes pass the upload check (e.g. an ID3 tag) can be read as an ffconcat/HLS/SDP
playlist that opens other files or the network. So the demuxer is fixed by the validated
extension and only the local `file` protocol is allowed. Header durations can be forged, so
the length limit and billing use the decoded audio, not what the container claims.
"""

import json
import logging
import shutil
import subprocess
import wave
from dataclasses import dataclass
from pathlib import Path

logger = logging.getLogger("app.ai")

SAMPLE_RATE = 16_000


class AudioError(Exception):
    code = "audio_extract_failed"
    message = "파일에서 소리를 꺼내지 못했어요. 파일이 손상되었거나 소리가 없는지 확인해 주세요."


class NoAudioError(AudioError):
    code = "no_audio_stream"
    message = "파일에 소리 트랙이 없어요."


class MediaTooLongError(AudioError):
    code = "media_too_long"

    def __init__(self, max_seconds: int) -> None:
        super().__init__()
        self.message = f"파일이 너무 길어요. {max_seconds // 60}분 이하의 파일을 사용해 주세요."


# Validated upload extension -> the only demuxer FFmpeg may use for it (app.services.file_types).
DEMUXERS = {
    "mp3": "mp3",
    "wav": "wav",
    "aac": "aac",
    "m4a": "mov",
    "mp4": "mov",
    "m4v": "mov",
    "mov": "mov",
    "ogg": "ogg",
    "flac": "flac",
    "webm": "matroska",
}


def _input_args(src: Path) -> list[str]:
    """`-f <demuxer>` from the file's extension; an unknown extension is never probed."""
    demuxer = DEMUXERS.get(src.suffix.lower().lstrip("."))
    if demuxer is None:
        logger.warning("unsupported media extension: %r", src.suffix[:10])
        raise AudioError()
    return ["-protocol_whitelist", "file", "-f", demuxer]


def _tool(name: str) -> str:
    """Absolute path of an FFmpeg binary (installed in the API/worker image)."""
    path = shutil.which(name)
    if path is None:
        logger.error("%s is not installed", name)
        raise AudioError()
    return path


@dataclass(frozen=True)
class AudioInfo:
    duration_seconds: float
    has_audio: bool


def probe(src: Path, timeout: int = 60) -> AudioInfo:
    try:
        out = subprocess.run(  # noqa: S603 - fixed argument list
            [
                _tool("ffprobe"),
                "-v",
                "error",
                *_input_args(src),
                "-print_format",
                "json",
                "-show_format",
                "-show_streams",
                str(src),
            ],  # fmt: skip
            capture_output=True,
            timeout=timeout,
            check=True,
        )
        data = json.loads(out.stdout or b"{}")
    except (subprocess.SubprocessError, OSError, ValueError) as exc:
        logger.warning("ffprobe failed: %s", type(exc).__name__)
        raise AudioError() from exc
    streams = data.get("streams") or []
    has_audio = any(s.get("codec_type") == "audio" for s in streams)
    try:
        duration = float((data.get("format") or {}).get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0.0
    return AudioInfo(duration_seconds=duration, has_audio=has_audio)


def extract_audio(src: Path, dst: Path, *, timeout: int, max_seconds: int) -> AudioInfo:
    """Writes `dst` as mono 16 kHz PCM WAV and returns the source duration.

    The duration is the longer of the container's claim and the decoded audio, so a file whose
    header claims a few seconds is still measured (and limited, and billed) by its real length.
    """
    info = probe(src)
    if not info.has_audio:
        raise NoAudioError()
    if info.duration_seconds > max_seconds:
        raise MediaTooLongError(max_seconds)
    cmd = [
        _tool("ffmpeg"), "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
        *_input_args(src), "-i", str(src),
        "-vn", "-sn", "-dn",
        "-ac", "1", "-ar", str(SAMPLE_RATE), "-c:a", "pcm_s16le",
        "-t", str(max_seconds + 1),  # one second over the limit shows the file is too long
        str(dst),
    ]  # fmt: skip
    try:
        subprocess.run(cmd, capture_output=True, timeout=timeout, check=True)  # noqa: S603
    except subprocess.TimeoutExpired as exc:
        dst.unlink(missing_ok=True)
        raise AudioError() from exc
    except (subprocess.CalledProcessError, OSError) as exc:
        dst.unlink(missing_ok=True)
        stderr = getattr(exc, "stderr", b"") or b""
        logger.warning("ffmpeg failed: %s", stderr.decode(errors="replace")[-300:])
        raise AudioError() from exc
    if not dst.is_file() or dst.stat().st_size <= 44:  # WAV header only = no samples
        dst.unlink(missing_ok=True)
        raise NoAudioError()
    try:
        decoded = decoded_seconds(dst)
    except AudioError:
        dst.unlink(missing_ok=True)
        raise
    if decoded > max_seconds:
        dst.unlink(missing_ok=True)
        raise MediaTooLongError(max_seconds)
    return AudioInfo(duration_seconds=max(info.duration_seconds, decoded), has_audio=True)


def decoded_seconds(wav: Path) -> float:
    """Length of the WAV written by `extract_audio` (sample frames, not file size: FFmpeg may add
    a metadata chunk)."""
    try:
        with wave.open(str(wav), "rb") as w:
            return w.getnframes() / w.getframerate()
    except (wave.Error, EOFError, OSError) as exc:
        raise AudioError() from exc
