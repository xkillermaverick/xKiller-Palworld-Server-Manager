"""Takes a picture file apart and puts it together again from the parts that are needed to show it.

Comments, the place and the camera, small programs behind the end of the picture and parts nobody knows are left out.
The picture itself is not touched, so a moving one still moves. A file that is not built the right way is refused.
"""

from __future__ import annotations

import struct
import zlib
from collections.abc import Callable, Iterator

from . import AirlockError

# Pictures larger than this are of no use on a screen, and some are made only to fill up the memory.
WIDEST = 16384
MOST_DOTS = 100_000_000

DAMAGED = "This picture is damaged."


def clean(bytData: bytes, strEnding: str) -> bytes:
    """The same picture with nothing in it but the picture."""
    try:
        return _CLEANERS[strEnding](bytData)
    except (IndexError, struct.error, zlib.error) as excError:
        raise AirlockError(DAMAGED) from excError


def moves(bytData: bytes, strEnding: str) -> bool:
    """Says if there is more than one picture in the file. Painting it again would only keep the first."""
    if strEnding == ".gif":
        return sum(1 for bytPart in _gif_parts(bytData) if bytPart[:1] == b",") > 1
    if strEnding == ".png":
        return any(bytName == b"acTL" for bytName, _bytWhole in _png_parts(bytData))
    return strEnding == ".webp" and any(bytName == b"ANIM" for bytName, _bytBody in _webp_parts(bytData))


def _check_size(intWide: int, intHigh: int) -> None:
    """Refuses a picture that would need far too much memory once it is unpacked."""
    if not (0 < intWide <= WIDEST and 0 < intHigh <= WIDEST) or intWide * intHigh > MOST_DOTS:
        raise AirlockError("This picture is too large. It can be 16384 dots wide at most.")


# PNG

_PNG_START = b"\x89PNG\r\n\x1a\n"
_PNG_KEPT = {b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND", b"gAMA", b"cHRM", b"sRGB", b"cICP", b"acTL", b"fcTL", b"fdAT"}


def _png_parts(bytData: bytes) -> Iterator[tuple[bytes, bytes]]:
    """Each part of a PNG picture with its name, up to the one that ends it."""
    intAt = len(_PNG_START)
    while True:
        intSize = int.from_bytes(bytData[intAt : intAt + 4])
        bytName, bytBody = bytData[intAt + 4 : intAt + 8], bytData[intAt + 8 : intAt + 8 + intSize]
        bytSum = bytData[intAt + 8 + intSize : intAt + 12 + intSize]
        if len(bytSum) != 4 or zlib.crc32(bytName + bytBody) != int.from_bytes(bytSum):
            raise AirlockError(DAMAGED)
        yield bytName, bytData[intAt : intAt + 12 + intSize]
        if bytName == b"IEND":
            return
        intAt += 12 + intSize


def _png(bytData: bytes) -> bytes:
    """Puts a PNG picture together again."""
    lstParts = list(_png_parts(bytData))
    if lstParts[0][0] != b"IHDR":
        raise AirlockError(DAMAGED)
    _check_size(*struct.unpack(">II", lstParts[0][1][8:16]))
    return _PNG_START + b"".join(bytWhole for bytName, bytWhole in lstParts if bytName in _PNG_KEPT)


# JPEG

_START, _END, _SCAN = 0xD8, 0xD9, 0xDA
# Frames, tables and distances between restarts. 0xC8 and 0xCC are not in use anywhere.
_JPEG_KEPT = {*range(0xC0, 0xC8), *range(0xC9, 0xD0), 0xDB, 0xDD} - {0xCC}
_FRAMES = {*range(0xC0, 0xD0)} - {0xC4, 0xC8, 0xCC}


def _turned(bytBody: bytes) -> int:
    """Which way a camera held the picture, from its hidden details. 1 is upright."""
    if not bytBody.startswith(b"Exif\0\0"):
        return 1
    bytFacts = bytBody[6:]
    strOrder = {b"II": "<", b"MM": ">"}.get(bytFacts[:2])
    if strOrder is None:
        return 1
    try:
        (intAt,) = struct.unpack(strOrder + "I", bytFacts[4:8])
        (intCount,) = struct.unpack(strOrder + "H", bytFacts[intAt : intAt + 2])
        for intIndex in range(min(intCount, 200)):
            intEntry = intAt + 2 + intIndex * 12
            intName, _intKind, _intMany, intValue = struct.unpack(strOrder + "HHIH", bytFacts[intEntry : intEntry + 10])
            if intName == 0x0112:
                return intValue if 1 <= intValue <= 8 else 1
    except struct.error:
        pass
    return 1


def _only_turned(intTurned: int) -> bytes:
    """Hidden details with nothing in them but which way is up."""
    bytFacts = b"Exif\0\0MM\0*\0\0\0\x08\0\x01" + struct.pack(">HHIHH", 0x0112, 3, 1, intTurned, 0) + b"\0\0\0\0"
    return b"\xff\xe1" + struct.pack(">H", len(bytFacts) + 2) + bytFacts


def _jpeg(bytData: bytes) -> bytes:
    """Puts a JPEG picture together again."""
    lstKept, intAt, intTurned, blnFrame = [b"\xff\xd8"], 2, 1, False
    while True:
        if bytData[intAt] != 0xFF:
            raise AirlockError(DAMAGED)
        while bytData[intAt + 1] == 0xFF:
            intAt += 1
        intMark = bytData[intAt + 1]
        if intMark == _END:
            break
        (intSize,) = struct.unpack(">H", bytData[intAt + 2 : intAt + 4])
        bytWhole = bytData[intAt : intAt + 2 + intSize]
        if intSize < 2 or len(bytWhole) != intSize + 2:
            raise AirlockError(DAMAGED)
        bytBody = bytWhole[4:]
        if intMark == 0xE1:
            intTurned = max(intTurned, _turned(bytBody))
        if intMark in _FRAMES:
            intHigh, intWide = struct.unpack(">HH", bytBody[1:5])
            _check_size(intWide, intHigh)
            blnFrame = True
        # The first ones say how the colors are to be read: the plain header, Adobe's, and the color profile.
        blnColors = (
            (intMark == 0xE0 and bytBody.startswith(b"JFIF\0"))
            or (intMark == 0xEE and bytBody.startswith(b"Adobe"))
            or (intMark == 0xE2 and bytBody.startswith(b"ICC_PROFILE\0"))
        )
        if intMark in _JPEG_KEPT or blnColors:
            lstKept.append(bytWhole)
        intAt += 2 + intSize
        if intMark == _SCAN:
            # The dots themselves. They go on until a mark that is neither a filler nor a restart.
            intEnd = intAt
            while True:
                intEnd = bytData.index(b"\xff", intEnd) if b"\xff" in bytData[intEnd : intEnd + 65536] else intEnd + 65536
                if intEnd + 1 >= len(bytData):
                    raise AirlockError(DAMAGED)
                if bytData[intEnd] == 0xFF and bytData[intEnd + 1] != 0 and not 0xD0 <= bytData[intEnd + 1] <= 0xD7:
                    break
                intEnd += 2 if bytData[intEnd] == 0xFF else 0
            lstKept += [bytWhole, bytData[intAt:intEnd]]
            intAt = intEnd
    if not blnFrame:
        raise AirlockError(DAMAGED)
    if intTurned != 1:
        lstKept.insert(1, _only_turned(intTurned))
    return b"".join(lstKept) + b"\xff\xd9"


# GIF


def _blocks_end(bytData: bytes, intAt: int) -> int:
    """Where a row of small blocks ends. Each begins with its length, and an empty one is the last."""
    while bytData[intAt]:
        intAt += 1 + bytData[intAt]
    return intAt + 1


def _gif_parts(bytData: bytes) -> Iterator[bytes]:
    """The head of a GIF picture, then every extension and every picture in it."""
    intAt = 13 + (3 << (bytData[10] & 7) + 1 if bytData[10] & 0x80 else 0)
    yield bytData[:intAt]
    while (bytFirst := bytData[intAt : intAt + 1]) != b";":
        if bytFirst == b"!":
            intEnd = _blocks_end(bytData, intAt + 2)
        elif bytFirst == b",":
            _check_size(*struct.unpack("<HH", bytData[intAt + 5 : intAt + 9]))
            intFlags = bytData[intAt + 9]
            intColors = 3 << (intFlags & 7) + 1 if intFlags & 0x80 else 0
            intEnd = _blocks_end(bytData, intAt + 10 + intColors + 1)
        else:
            raise AirlockError(DAMAGED)
        yield bytData[intAt:intEnd]
        intAt = intEnd


def _gif(bytData: bytes) -> bytes:
    """Puts a GIF picture together again, with how long each picture stays and how often it starts over."""
    lstParts = list(_gif_parts(bytData))
    _check_size(*struct.unpack("<HH", bytData[6:10]))

    def needed(bytPart: bytes) -> bool:
        """Says if an extension changes how the picture moves."""
        return bytPart[:2] == b"!\xf9" or bytPart[:14] in (b"!\xff\x0bNETSCAPE2.0", b"!\xff\x0bANIMEXTS1.0")

    return lstParts[0] + b"".join(bytOne for bytOne in lstParts[1:] if bytOne[:1] == b"," or needed(bytOne)) + b";"


# WebP

_WEBP_KEPT = {b"VP8 ", b"VP8L", b"VP8X", b"ALPH", b"ANIM", b"ANMF", b"ICCP"}


def _webp_parts(bytData: bytes) -> Iterator[tuple[bytes, bytes]]:
    """Each part of a WebP picture with its name. What stands behind the end is not looked at."""
    intAt, intEnd = 12, 8 + int.from_bytes(bytData[4:8], "little")
    if intEnd > len(bytData) + 1:
        raise AirlockError(DAMAGED)
    while intAt + 8 <= intEnd:
        intSize = int.from_bytes(bytData[intAt + 4 : intAt + 8], "little")
        bytBody = bytData[intAt + 8 : intAt + 8 + intSize]
        if len(bytBody) != intSize:
            raise AirlockError(DAMAGED)
        yield bytData[intAt : intAt + 4], bytBody
        intAt += 8 + intSize + intSize % 2


def _webp(bytData: bytes) -> bytes:
    """Puts a WebP picture together again."""
    bytAll, blnPicture = b"", False
    for bytName, bytBody in _webp_parts(bytData):
        if bytName not in _WEBP_KEPT:
            continue
        blnPicture |= bytName in (b"VP8 ", b"VP8L", b"ANMF")
        if bytName == b"VP8X":
            _check_size(int.from_bytes(bytBody[4:7], "little") + 1, int.from_bytes(bytBody[7:10], "little") + 1)
            # The notes on the camera and the place are left out, so the head must not promise them.
            bytBody = bytes([bytBody[0] & ~0x0C]) + bytBody[1:]
        elif bytName == b"VP8L":
            intBits = int.from_bytes(bytBody[1:5], "little")
            _check_size((intBits & 0x3FFF) + 1, (intBits >> 14 & 0x3FFF) + 1)
        elif bytName == b"VP8 ":
            _check_size(*(intOne & 0x3FFF for intOne in struct.unpack("<HH", bytBody[6:10])))
        bytAll += bytName + struct.pack("<I", len(bytBody)) + bytBody + b"\0" * (len(bytBody) % 2)
    if not blnPicture:
        raise AirlockError(DAMAGED)
    return b"RIFF" + struct.pack("<I", len(bytAll) + 4) + b"WEBP" + bytAll


def _avif(bytData: bytes) -> bytes:
    """Checks that an AVIF picture is made of whole boxes. Its parts point at each other, so none can be left out."""
    intAt = 0
    while intAt < len(bytData):
        intSize, bytName = int.from_bytes(bytData[intAt : intAt + 4]), bytData[intAt + 4 : intAt + 8]
        if intSize < 8 or intAt + intSize > len(bytData) or bytName not in (b"ftyp", b"meta", b"mdat", b"free", b"moov"):
            raise AirlockError(DAMAGED)
        intAt += intSize
    return bytData


_CLEANERS: dict[str, Callable[[bytes], bytes]] = {
    ".png": _png,
    ".jpg": _jpeg,
    ".gif": _gif,
    ".webp": _webp,
    ".avif": _avif,
}
