"""Finds what does not belong in a world: data after the end of a save, a program inside one, and programs beside it.

A save cannot run by itself, so none of this harms anybody just by being there. But a save is made of nothing except the
game's own values. Whatever else is in it came from outside, may break the world, and does not get passed on this way.

The end of a save is known exactly: a list of values ends with the word "None", and four zero bytes follow. That was so
in each of the 56 real saves this was tried with, from Palworld 0.1 to 1.0 and in both ways of packing.
"""

from __future__ import annotations

import contextlib
import re
from collections.abc import Iterator
from pathlib import Path

from xkpal.core.text import size
from xkpal.core.worlds.savefile import LARGEST, SaveFile
from xkpal.core.worlds.tags import TagError, list_end, read_header

# What the engine writes after the last value.
_AFTER = 4
# The beginnings of programs and packed files. Two letters are found everywhere, so `_is_real` looks closer.
_BEGINNINGS = re.compile(rb"MZ|\x7fELF|\xcf\xfa\xed\xfe|PK\x03\x04", re.DOTALL)
PACKED = "a packed file"
# Ways to pack that a ZIP file can name.
_ZIP_WAYS = {0, 8, 9, 12, 14, 93, 95, 98, 99}
# Files that can run on some computer. A mod's script counts too: mods have a folder of their own.
_RUNS = {
    *(".exe", ".dll", ".com", ".scr", ".msi", ".bat", ".cmd", ".ps1", ".psm1", ".vbs", ".vbe", ".js", ".jse", ".wsf"),
    *(".hta", ".lnk", ".jar", ".so", ".dylib", ".sh", ".py", ".lua"),
}
# A world has a few files for each player. A folder with more than this is something else, and is not searched forever.
_MOST_FILES = 20_000


def save_end(bytData: bytes | bytearray) -> int:
    """Where the save ends. Zero when its values cannot be read, which the check of the values says by itself."""
    try:
        _strClass, intAt = read_header(bytData)
        _dicTags, intEnd = list_end(bytData, intAt, len(bytData))
    except TagError:
        return 0
    return min(intEnd + _AFTER, len(bytData))


def _is_real(bytData: bytes | bytearray, intAt: int) -> str:
    """Says what starts at a place, in words. Nothing when the letters are there by chance."""
    bytStart = bytes(bytData[intAt : intAt + 64])
    if len(bytStart) < 32:
        return ""
    if bytStart[:2] == b"MZ":
        # A Windows program says at a fixed place where its second beginning is.
        intSecond = int.from_bytes(bytStart[60:64], "little")
        blnReal = 64 <= intSecond <= 4096 and bytData[intAt + intSecond : intAt + intSecond + 4] == b"PE\0\0"
        return "a Windows program" if blnReal else ""
    if bytStart[:4] == b"\x7fELF":
        return "a Linux program" if bytStart[4] in (1, 2) and bytStart[5] in (1, 2) and bytStart[6] == 1 else ""
    if bytStart[:4] == b"PK\x03\x04":
        intWay, intName = int.from_bytes(bytStart[8:10], "little"), int.from_bytes(bytStart[26:28], "little")
        blnReal = bytStart[4] <= 63 and intWay in _ZIP_WAYS and 0 < intName <= 260 and min(bytStart[30:32]) >= 32
        return PACKED if blnReal else ""
    # A Mac program names its kind of processor next, and what it is.
    blnReal = bytStart[4:8] in (b"\x07\0\0\x01", b"\x0c\0\0\x01") and 1 <= int.from_bytes(bytStart[12:16], "little") <= 12
    return "a Mac program" if blnReal else ""


def program_in(bytData: bytes | bytearray, intTo: int = LARGEST) -> str:
    """The first program or packed file in some data, in words. Nothing when there is none."""
    for mchStart in _BEGINNINGS.finditer(bytData, 0, intTo):
        if strWhat := _is_real(bytData, mchStart.start()):
            return strWhat
    return ""


def is_program(pthFile: Path) -> str:
    """Says if a whole file is a program or a packed file, whatever it is called."""
    try:
        with pthFile.open("rb") as filOpen:
            bytStart = filOpen.read(8192)
    except OSError:
        return ""
    return _is_real(bytStart, 0) if _BEGINNINGS.match(bytStart) else ""


def behind_end(objSave: SaveFile) -> str:
    """Says what is after the end of a save. Zeros do not count: a disk leaves those behind after a power cut."""
    intEnd = save_end(objSave.bytData)
    bytMore = objSave.bytAfter + (bytes(objSave.bytData[intEnd:]) if intEnd else b"")
    if not bytMore.strip(b"\0"):
        return ""
    strWhat = program_in(bytMore)
    return f"After the end of the save there are {size(len(bytMore))} that do not belong there" + (
        f", and {strWhat} is in them." if strWhat else "."
    )


def cut(objSave: SaveFile) -> None:
    """Takes away what is after the end of a save."""
    objSave.bytAfter = b""
    if intEnd := save_end(objSave.bytData):
        del objSave.bytData[intEnd:]


def inside(objSave: SaveFile) -> str:
    """Says if there is a program in the middle of a save. It cannot be cut out without breaking the save."""
    strWhat = program_in(objSave.bytData, save_end(objSave.bytData) or LARGEST)
    return f"Inside the save there is {strWhat}. The game never puts one there." if strWhat else ""


def strangers(pthWorld: Path) -> Iterator[tuple[str, str]]:
    """Programs beside the saves: each file's name in the world's folder, and why it does not belong there."""
    if not pthWorld.is_dir():
        return
    for intSeen, pthFile in enumerate(pthWorld.rglob("*")):
        if intSeen >= _MOST_FILES:
            return
        with contextlib.suppress(OSError):
            if pthFile.is_symlink() or not pthFile.is_file():
                continue
            strEnding = pthFile.suffix.lower()
            if strEnding == ".sav":
                # The check of the save itself says when it is a program, and knows how to get the real one back.
                continue
            strWhat = is_program(pthFile)
            if strWhat == PACKED:
                # Somebody keeps a backup here. That is untidy, and nothing else.
                strWhat = ""
            if strWhat or strEnding in _RUNS:
                strFile = pthFile.relative_to(pthWorld).as_posix()
                yield strFile, f"This is {strWhat or 'a file that can run'}. The game never puts one into a world's folder."
