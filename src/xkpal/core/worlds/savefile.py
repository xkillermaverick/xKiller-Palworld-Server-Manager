"""Opens and writes Palworld's `.sav` files.

A save is a short header and packed data. Palworld has used two ways of packing:

- "PlZ", the common zlib, once ("1") or twice ("2"),
- "PlM", which the game writes today. `unpack` reads it.

The game reads both, and writes its own kind again at the next save, so this app always writes "PlZ".
A file from a Mac or from the Xbox app may have a second header in front, marked "CNK".
"""

from __future__ import annotations

import zlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from xkpal.core.files import write_atomic
from xkpal.core.worlds.unpack import UnpackError, unpack

HEADER = 12
# The largest worlds people have shared are around 300 MB unpacked. A header that promises more is damaged or a trap.
LARGEST = 1 << 30
START = b"GVAS"
# The game's own habit: the big files are packed twice.
_TWICE = {"level", "localdata"}


class SaveError(Exception):
    """This file cannot be used, with a reason people can read."""


@dataclass(slots=True)
class SaveFile:
    """An opened save."""

    bytData: bytearray
    strPacking: str
    # What the file holds after the packed save. The game ignores it, and it is never written again.
    bytAfter: bytes = b""

    def packed(self, blnTwice: bool = False) -> bytes:
        """The file as the game reads it."""
        bytOnce = zlib.compress(bytes(self.bytData), 6)
        bytHead = len(self.bytData).to_bytes(4, "little") + len(bytOnce).to_bytes(4, "little")
        return bytHead + (b"PlZ2" + zlib.compress(bytOnce, 6) if blnTwice else b"PlZ1" + bytOnce)

    def write(self, pthFile: Path) -> None:
        """Writes the file, and reads it again before it counts as written."""
        bytPacked = self.packed(pthFile.name.partition(".")[0].lower() in _TWICE)
        if open_bytes(bytPacked).bytData != self.bytData:
            raise SaveError("The save could not be written without a mistake.")
        pthFile.parent.mkdir(parents=True, exist_ok=True)
        write_atomic(pthFile, bytPacked)


def _unzip(bytPacked: bytes, intSize: int) -> tuple[bytes, bytes]:
    """Unpacks zlib, and never makes more than what was promised. Also says what was after it."""
    objZip = zlib.decompressobj()
    bytOut = objZip.decompress(bytPacked, intSize + 1)
    if len(bytOut) != intSize or not objZip.eof:
        raise SaveError("The file ends too early or is damaged.")
    return bytOut, objZip.unused_data


def open_bytes(bytFile: bytes, fncShow: Callable[[float], None] | None = None) -> SaveFile:
    """Opens a save that is already in memory."""
    if bytFile[:4] == START:
        return SaveFile(bytearray(bytFile), "none")
    if not bytFile.strip(b"\0"):
        raise SaveError("The file is empty." if not bytFile else "The file holds only zeros, as after a power cut.")
    intFrom = HEADER if bytFile[8:11] == b"CNK" else 0
    bytHead = bytFile[intFrom : intFrom + HEADER]
    if len(bytHead) < HEADER or bytHead[8:11] not in {b"PlZ", b"PlM"}:
        raise SaveError("This is not a Palworld save, or its beginning is damaged.")
    intSize = int.from_bytes(bytHead[:4], "little")
    intPacked = int.from_bytes(bytHead[4:8], "little")
    bytBody = bytFile[intFrom + HEADER :]
    strPacking = bytHead[8:12].decode("ascii", "replace")
    if intSize > LARGEST or intPacked > LARGEST:
        raise SaveError("The file says it is larger than any world, so its beginning is damaged.")
    try:
        if strPacking == "PlZ1":
            bytData: bytes | bytearray
            bytData, bytAfter = _unzip(bytBody, intSize)
        elif strPacking == "PlZ2":
            bytOnce, bytAfter = _unzip(bytBody, intPacked)
            bytData, bytBetween = _unzip(bytOnce, intSize)
            bytAfter += bytBetween
        elif strPacking == "PlM1":
            if len(bytBody) < intPacked:
                raise SaveError("The file ends too early.")
            bytData, bytAfter = unpack(bytBody, intSize, fncShow), bytBody[intPacked:]
        else:
            raise SaveError("The save is packed in a way this app does not know yet.")
    except zlib.error as excWhy:
        raise SaveError("The file is damaged.") from excWhy
    except UnpackError as excWhy:
        raise SaveError(str(excWhy)) from excWhy
    if bytData[:4] != START:
        raise SaveError("The file opens, but there is no save in it.")
    return SaveFile(bytearray(bytData), strPacking, bytAfter)


def begins_well(pthFile: Path) -> bool:
    """Says if a file begins like a save. That takes no time, and tells nothing about the rest of it."""
    with pthFile.open("rb") as filOpen:
        bytHead = filOpen.read(HEADER * 2)
    if bytHead[:4] == START:
        return True
    intFrom = HEADER if bytHead[8:11] == b"CNK" else 0
    return bytHead[intFrom + 8 : intFrom + 11] in {b"PlZ", b"PlM"}


def open_file(pthFile: Path, fncShow: Callable[[float], None] | None = None) -> SaveFile:
    """Opens a save from a disk."""
    try:
        if pthFile.stat().st_size > LARGEST:
            raise SaveError("The file is larger than any world.")
        return open_bytes(pthFile.read_bytes(), fncShow)
    except OSError as excWhy:
        raise SaveError(f"The file cannot be read: {excWhy.strerror or excWhy}") from excWhy
