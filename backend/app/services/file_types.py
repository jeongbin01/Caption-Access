"""What may be uploaded, checked three ways: extension, declared MIME type and the file's
own leading bytes. All three must agree, so a renamed .exe or HTML page is rejected."""

from dataclasses import dataclass


@dataclass(frozen=True)
class FileType:
    kind: str  # media_assets.kind
    ext: str
    mime: str  # canonical type stored and served
    aliases: frozenset[str]


def _t(kind: str, ext: str, mime: str, *aliases: str) -> FileType:
    return FileType(kind, ext, mime, frozenset({mime, *aliases}))


TYPES: list[FileType] = [
    _t("audio", "mp3", "audio/mpeg", "audio/mp3"),
    _t("audio", "wav", "audio/wav", "audio/x-wav", "audio/wave", "audio/vnd.wave"),
    _t("audio", "m4a", "audio/mp4", "audio/x-m4a", "audio/m4a"),
    _t("audio", "aac", "audio/aac", "audio/x-aac"),
    _t("audio", "ogg", "audio/ogg", "audio/opus"),
    _t("audio", "flac", "audio/flac", "audio/x-flac"),
    _t("audio", "webm", "audio/webm"),
    _t("video", "mp4", "video/mp4"),
    _t("video", "m4v", "video/mp4", "video/x-m4v"),
    _t("video", "mov", "video/quicktime"),
    _t("video", "webm", "video/webm"),
]

SNIFF_BYTES = 64


def _signature(head: bytes) -> str | None:
    """Container family from magic bytes."""
    if head.startswith(b"ID3") or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0 and head[1] & 0x06):
        return "mpeg"  # MP3 (ID3 tag or MPEG audio frame sync, layer bits set)
    if len(head) > 1 and head[0] == 0xFF and head[1] & 0xF6 == 0xF0:
        return "adts"  # AAC ADTS
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "wave"
    if head[4:8] == b"ftyp":
        return "isobmff"  # MP4 / M4A / MOV
    if head[4:8] in (b"moov", b"mdat", b"wide", b"free"):
        return "isobmff"  # older QuickTime files
    if head[:4] == b"\x1a\x45\xdf\xa3":
        return "ebml"  # WebM / Matroska
    if head[:4] == b"OggS":
        return "ogg"
    if head[:4] == b"fLaC":
        return "flac"
    return None


_FAMILY = {
    "mp3": {"mpeg"},
    "aac": {"adts"},
    "wav": {"wave"},
    "m4a": {"isobmff"},
    "mp4": {"isobmff"},
    "m4v": {"isobmff"},
    "mov": {"isobmff"},
    "webm": {"ebml"},
    "ogg": {"ogg"},
    "flac": {"flac"},
}


class FileTypeError(ValueError):
    pass


def extension_of(filename: str) -> str:
    name = filename.rsplit("/", 1)[-1].rsplit("\\", 1)[-1]
    return name.rsplit(".", 1)[-1].lower() if "." in name else ""


def resolve_type(kind: str, filename: str, declared_mime: str) -> FileType:
    """Checks the claim before any byte is stored."""
    ext = extension_of(filename)
    mime = declared_mime.split(";", 1)[0].strip().lower()
    for t in TYPES:
        if t.kind == kind and t.ext == ext and mime in t.aliases:
            return t
    raise FileTypeError("unsupported")


def check_content(file_type: FileType, head: bytes) -> None:
    """Checks the actual bytes against the claimed type."""
    family = _signature(head)
    if family is None or family not in _FAMILY[file_type.ext]:
        raise FileTypeError("content mismatch")


def safe_display_name(filename: str) -> str:
    """Original name for display only (never used as a path): no directories or control chars."""
    name = filename.replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(ch for ch in name if ch.isprintable() and ch not in '<>:"|?*').strip(" .")
    return name[:255] or "media"
