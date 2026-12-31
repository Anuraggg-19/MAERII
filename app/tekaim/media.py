"""Uploaded files: type detection, size limits, metadata removal and storage.

The type comes from the file's content, never its name. Hidden location data is
removed because contributors are promised that their exact place is not published.
"""
from __future__ import annotations

import hashlib
import os
import struct
import uuid
from pathlib import Path
from typing import BinaryIO, Iterator, Optional

from PIL import Image, ImageOps, UnidentifiedImageError

from .accounts import AccountError

MB = 1024 * 1024
# Audio and documents share one allowance.
LIMITS = {
    "photo": {"label": "photos", "max_bytes": 5 * MB, "max_count": 5, "group": ["photo"]},
    "video": {"label": "videos", "max_bytes": 50 * MB, "max_count": 1, "group": ["video"]},
    "audio": {"label": "audio files or documents", "max_bytes": 10 * MB, "max_count": 2, "group": ["audio", "document"]},
    "document": {"label": "audio files or documents", "max_bytes": 10 * MB, "max_count": 2, "group": ["audio", "document"]},
}
STAGES = {
    "raw": "The raw material", "collection": "Collecting", "processing": "Processing",
    "product": "Finished product", "other": "Something else",
}
EXTENSIONS = {
    "image/jpeg": "jpg", "video/mp4": "mp4", "video/quicktime": "mov", "video/webm": "webm", "audio/mpeg": "mp3",
    "audio/mp4": "m4a", "audio/ogg": "ogg", "audio/wav": "wav", "application/pdf": "pdf",
}
MAX_PIXELS = 50_000_000
HEAD = 4096
ACCEPTED = "Use a JPG, PNG or WebP photo, an MP4, MOV or WebM video, an MP3, M4A, OGG or WAV recording, or a PDF"


class MediaError(AccountError):
    """The file cannot be accepted; safe to show to the user."""


def detect(head: bytes) -> tuple[str, str]:
    """Return (kind, mime) from the first bytes of a file."""
    if head[:3] == b"\xff\xd8\xff" or head[:8] == b"\x89PNG\r\n\x1a\n" or (head[:4] == b"RIFF" and head[8:12] == b"WEBP"):
        return "photo", "image/jpeg"  # every photo is saved again as JPEG
    if head[4:8] == b"ftyp":
        brand = head[8:12]
        if brand in (b"heic", b"heix", b"hevc", b"mif1", b"msf1", b"avif"):
            raise MediaError("This iPhone photo format (HEIC) is not supported. Save or share it as JPG first")
        if brand in (b"M4A ", b"M4B "):
            return "audio", "audio/mp4"
        return "video", "video/quicktime" if brand == b"qt  " else "video/mp4"
    if head[:4] == b"\x1aE\xdf\xa3" and b"webm" in head[:64]:
        return "video", "video/webm"
    if head[:4] == b"RIFF" and head[8:12] == b"WAVE":
        return "audio", "audio/wav"
    if head[:4] == b"OggS":
        return "audio", "audio/ogg"
    if head[:3] == b"ID3" or (len(head) > 1 and head[0] == 0xFF and head[1] & 0xE0 == 0xE0 and head[1] & 0x06):
        return "audio", "audio/mpeg"
    if head[:5] == b"%PDF-":
        return "document", "application/pdf"
    raise MediaError(ACCEPTED)


def check_size(kind: str, size: int) -> None:
    limit = LIMITS[kind]["max_bytes"]
    if size > limit:
        raise MediaError(f"This file is too big. The limit is {limit // MB} MB for a {kind}")


class Incoming:
    """Receives a file piece by piece, stopping as soon as it breaks a rule."""

    def __init__(self, output: BinaryIO):
        self.output, self.head, self.size = output, b"", 0
        self.kind: Optional[str] = None
        self.mime = ""

    def write(self, chunk: bytes) -> None:
        self.size += len(chunk)
        self.output.write(chunk)
        if self.kind is None:
            self.head += chunk[:HEAD]
            if len(self.head) >= HEAD:
                self.kind, self.mime = detect(self.head)
        if self.kind:
            check_size(self.kind, self.size)

    def finish(self) -> None:
        if not self.size:
            raise MediaError("The file is empty")
        if self.kind is None:
            self.kind, self.mime = detect(self.head)
        check_size(self.kind, self.size)


# ── Removing hidden metadata ────────────────────────────────────────────────

def _clean_photo(path: Path) -> None:
    """Redraw the photo, which leaves location, device and time data behind."""
    try:
        with Image.open(path, formats=("JPEG", "PNG", "WEBP")) as source:
            if source.width * source.height > MAX_PIXELS:
                raise MediaError("This photo has too many pixels. Use a smaller version")
            image = ImageOps.exif_transpose(source)
            if image.mode in ("RGBA", "LA", "PA") or "transparency" in image.info:
                image = image.convert("RGBA")
                paper = Image.new("RGBA", image.size, "white")
                image = Image.alpha_composite(paper, image)
            clean = Image.new("RGB", image.size)
            clean.paste(image.convert("RGB"))
    except MediaError:
        raise
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError, SyntaxError, ValueError):
        raise MediaError("This photo is damaged and cannot be opened") from None
    clean.save(path, "JPEG", quality=88, optimize=True)


def _boxes(file: BinaryIO, start: int, end: int) -> Iterator[tuple[int, bytes, int, int]]:
    """Yield (offset, type, content start, content end) for each MP4 box."""
    while start < end:
        file.seek(start)
        header = file.read(16)
        if end - start < 8 or len(header) < 8:
            raise MediaError("This recording is damaged or incomplete")
        size, kind = struct.unpack(">I4s", header[:8])
        content = start + 8
        if size == 1 and len(header) == 16:
            size, content = struct.unpack(">Q", header[8:])[0], start + 16
        elif size == 0:
            size = end - start
        if size < content - start or start + size > end:
            raise MediaError("This recording is damaged or incomplete")
        yield start, kind, content, start + size
        start += size


def _clean_mp4(path: Path) -> bool:
    """Blank out metadata boxes in place, keeping every offset. Returns whether it has pictures."""
    has_video = has_track = False
    with path.open("r+b") as file:
        def blank(content: int, end: int, offset: int) -> None:
            file.seek(offset + 4)
            file.write(b"free")
            file.seek(content)
            remaining = end - content
            while remaining:
                remaining -= file.write(b"\0" * min(remaining, MB))

        def visit(start: int, end: int) -> None:
            nonlocal has_video, has_track
            for offset, kind, content, stop in list(_boxes(file, start, end)):
                if kind in (b"udta", b"meta", b"uuid"):
                    blank(content, stop, offset)
                elif kind in (b"moov", b"trak", b"mdia"):
                    has_track = has_track or kind == b"trak"
                    visit(content, stop)
                elif kind == b"hdlr":
                    file.seek(content + 8)
                    has_video = has_video or file.read(4) == b"vide"

        visit(0, path.stat().st_size)
    if not has_track:
        raise MediaError("This recording is damaged or incomplete")
    return has_video


def prepare(path: Path, incoming: Incoming) -> dict:
    """Clean a fully received file and describe it."""
    kind, mime = incoming.kind, incoming.mime
    if kind == "photo":
        _clean_photo(path)
    elif mime in ("video/mp4", "video/quicktime", "audio/mp4"):
        # Phone voice recorders often label sound-only files as video.
        if _clean_mp4(path):
            kind, mime = "video", mime if kind == "video" else "video/mp4"
        else:
            kind, mime = "audio", "audio/mp4"
            check_size(kind, incoming.size)
    digest = hashlib.sha256()
    with path.open("rb") as file:
        while chunk := file.read(MB):
            digest.update(chunk)
    return {"kind": kind, "mime": mime, "size": path.stat().st_size, "sha256": digest.hexdigest()}


# ── Storage ─────────────────────────────────────────────────────────────────

class LocalFiles:
    """Keeps files in one folder. A cloud version only needs these same four methods."""

    def __init__(self, folder: Path):
        self.folder = Path(folder)

    def temporary(self) -> Path:
        self.folder.mkdir(parents=True, exist_ok=True)
        return self.folder / f"{uuid.uuid4()}.part"

    def keep(self, temporary: Path, media_id: str) -> None:
        os.replace(temporary, self.folder / media_id)

    def path(self, media_id: str) -> Optional[Path]:
        path = self.folder / media_id
        return path if path.is_file() else None

    def delete(self, media_id: str) -> None:
        (self.folder / media_id).unlink(missing_ok=True)
