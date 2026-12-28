"""Which pictures and videos the app and the browser can show, and how to tell them apart by their first bytes."""

from __future__ import annotations

from pathlib import Path

# For each ending: the bytes to look for, where they stand, and what a browser calls it.
# SVG is missing on purpose. It is a small web page that can bring code of its own.
PICTURES = {
    ".png": (b"\x89PNG\r\n\x1a\n", 0, "image/png"),
    ".jpg": (b"\xff\xd8\xff", 0, "image/jpeg"),
    ".gif": (b"GIF8", 0, "image/gif"),
    ".webp": (b"WEBP", 8, "image/webp"),
    ".avif": (b"ftypavi", 4, "image/avif"),
}
FILMS = {".webm": (b"\x1aE\xdf\xa3", 0, "video/webm"), ".mp4": (b"ftyp", 4, "video/mp4")}
SHOWN = {strEnding: tupKind[2] for strEnding, tupKind in {**PICTURES, **FILMS}.items()}
# As many of the first bytes as are needed to tell.
FIRST = 16
# Phones save their pictures this way. No browser but Safari shows them, so the user hears what to do instead.
_PHONE = (b"ftyphei", b"ftyphev", b"ftypmif")


def of(bytFirst: bytes) -> str:
    """The ending that fits the first bytes of a picture or a video. Empty for everything else."""
    if bytFirst[4:11] in _PHONE:
        return ""
    for strEnding, (bytMark, intAt, _strType) in {**PICTURES, **FILMS}.items():
        if bytFirst[intAt : intAt + len(bytMark)] == bytMark:
            return strEnding
    return ""


def of_file(pthFile: Path) -> str:
    """The same for a file on the disk."""
    with pthFile.open("rb") as filOne:
        return of(filOne.read(FIRST))


def from_phone(bytFirst: bytes) -> bool:
    """Says if this is a HEIC picture."""
    return bytFirst[4:11] in _PHONE
