"""FFmpeg audio extraction and the provider contract (no database)."""

import shutil
import subprocess
import wave
from pathlib import Path

import pytest

from app.ai import audio
from app.ai.providers import NotConfiguredProvider, ProviderUnavailableError, get_provider
from app.core.config import Settings

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg가 없으면 건너뜀")


def _ffmpeg(*args: str) -> None:
    subprocess.run(["ffmpeg", "-nostdin", "-loglevel", "error", "-y", *args], check=True)  # noqa: S603, S607


@pytest.fixture
def tone_video(tmp_path: Path) -> Path:
    """2 s video with a 440 Hz tone."""
    out = tmp_path / "clip.mp4"
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=2", "-f", "lavfi", "-i", "color=size=64x64:duration=2",
            "-shortest", "-c:v", "mpeg4", "-c:a", "aac", str(out))  # fmt: skip
    return out


@needs_ffmpeg
def test_extracts_mono_16k_wav_without_video(tone_video: Path, tmp_path: Path) -> None:
    dst = tmp_path / "audio.wav"
    info = audio.extract_audio(tone_video, dst, timeout=60, max_seconds=600)
    assert 1.5 < info.duration_seconds < 2.5 and info.has_audio
    with wave.open(str(dst)) as w:
        assert (w.getnchannels(), w.getframerate(), w.getsampwidth()) == (1, 16_000, 2)
        assert 1.5 < w.getnframes() / w.getframerate() < 2.5


@needs_ffmpeg
def test_rejects_silent_video_long_media_and_garbage(tmp_path: Path, tone_video: Path) -> None:
    silent = tmp_path / "silent.mp4"
    _ffmpeg("-f", "lavfi", "-i", "color=size=64x64:duration=1", "-c:v", "mpeg4", str(silent))
    with pytest.raises(audio.NoAudioError):
        audio.extract_audio(silent, tmp_path / "a.wav", timeout=60, max_seconds=600)
    with pytest.raises(audio.MediaTooLongError):
        audio.extract_audio(tone_video, tmp_path / "b.wav", timeout=60, max_seconds=1)
    garbage = tmp_path / "garbage.mp4"
    garbage.write_bytes(b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 200)
    with pytest.raises(audio.AudioError):
        audio.extract_audio(garbage, tmp_path / "c.wav", timeout=60, max_seconds=600)
    assert not (tmp_path / "c.wav").exists()


def test_no_provider_is_configured_and_none_fabricates_output(tmp_path: Path) -> None:
    provider = get_provider(Settings(database_url="postgresql://u:p@localhost/db"))  # type: ignore[arg-type]
    assert isinstance(provider, NotConfiguredProvider)
    assert provider.available() is False
    with pytest.raises(ProviderUnavailableError):
        provider.transcribe(tmp_path / "x.wav", "ko", lambda _progress: None)


# --- STEP 08: untrusted uploads must not steer FFmpeg (fixed demuxer, file protocol, real length) ---


def _id3(payload: bytes) -> bytes:
    """Empty ID3v2 tag (passes the upload signature check) followed by `payload`."""
    return b"ID3\x04\x00\x00\x00\x00\x00\x00" + payload


@needs_ffmpeg
@pytest.mark.parametrize(
    "payload",
    [
        b"ffconcat version 1.0\nfile neighbour.wav\n",
        b"#EXTM3U\n#EXT-X-TARGETDURATION:10\n#EXTINF:10,\nneighbour.wav\n#EXT-X-ENDLIST\n",
        b"v=0\no=- 0 0 IN IP4 127.0.0.1\ns=x\nc=IN IP4 127.0.0.1\nt=0 0\nm=audio 18082 RTP/AVP 0\n",
    ],
    ids=["ffconcat", "hls", "sdp"],
)
def test_playlist_disguised_as_mp3_never_reads_other_files(tmp_path: Path, payload: bytes) -> None:
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=2", str(tmp_path / "neighbour.wav"))
    src = tmp_path / "source.mp3"
    src.write_bytes(_id3(payload))
    with pytest.raises(audio.AudioError):
        audio.extract_audio(src, tmp_path / "audio.wav", timeout=60, max_seconds=600)
    assert not (tmp_path / "audio.wav").exists()


@needs_ffmpeg
def test_unknown_extension_is_never_probed(tmp_path: Path) -> None:
    src = tmp_path / "source.m3u8"
    src.write_bytes(b"#EXTM3U\n")
    with pytest.raises(audio.AudioError):
        audio.extract_audio(src, tmp_path / "audio.wav", timeout=60, max_seconds=600)


def _forge_mp4_duration(path: Path, seconds: int) -> None:
    """Rewrites mvhd/mdhd/tkhd durations (version 0 boxes) so the header claims `seconds`."""
    b = bytearray(path.read_bytes())
    for box in (b"mvhd", b"mdhd", b"tkhd"):
        start = 0
        while (i := b.find(box, start)) >= 0:
            assert b[i + 4] == 0
            if box == b"tkhd":
                scale, off = 1000, i + 4 + 4 + 8 + 8  # tkhd duration is in movie timescale (1000)
            else:
                scale, off = int.from_bytes(b[i + 16 : i + 20], "big"), i + 4 + 4 + 8 + 4
            b[off : off + 4] = (seconds * scale).to_bytes(4, "big")
            start = i + 4
    path.write_bytes(bytes(b))


@needs_ffmpeg
def test_forged_short_duration_is_measured_by_decoded_audio(tmp_path: Path) -> None:
    src = tmp_path / "long.m4a"
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=300:duration=20", "-c:a", "aac", "-movflags", "+faststart", str(src))
    _forge_mp4_duration(src, 2)
    assert audio.probe(src).duration_seconds < 3  # the header lies
    with pytest.raises(audio.MediaTooLongError):
        audio.extract_audio(src, tmp_path / "a.wav", timeout=60, max_seconds=10)
    assert not (tmp_path / "a.wav").exists()
    info = audio.extract_audio(src, tmp_path / "b.wav", timeout=60, max_seconds=600)
    assert info.duration_seconds > 19  # billed by what was decoded, not by the forged 2 s


@needs_ffmpeg
@pytest.mark.parametrize(
    ("ext", "codec"),
    [
        ("mp3", ["-c:a", "libmp3lame"]),
        ("wav", []),
        ("aac", ["-c:a", "aac"]),
        ("m4a", ["-c:a", "aac"]),
        ("mp4", ["-c:a", "aac"]),
        ("m4v", ["-c:a", "aac", "-f", "mp4"]),
        ("mov", ["-c:a", "aac"]),
        ("ogg", ["-c:a", "libopus"]),
        ("flac", []),
        ("webm", ["-c:a", "libopus"]),
    ],
)
def test_every_allowed_type_decodes_with_its_fixed_demuxer(tmp_path: Path, ext: str, codec: list[str]) -> None:
    src = tmp_path / f"source.{ext}"
    _ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:duration=2", *codec, str(src))
    info = audio.extract_audio(src, tmp_path / "audio.wav", timeout=60, max_seconds=600)
    assert 1.5 < info.duration_seconds < 2.6


def test_onnxruntime_telemetry_is_switched_off_before_ai_code_runs() -> None:
    """STEP 08: onnxruntime's 1DS telemetry connected to a Microsoft endpoint from the AI worker."""
    import os

    import app.ai  # noqa: F401

    assert os.environ["ORT_DISABLE_TELEMETRY"] == "1"
