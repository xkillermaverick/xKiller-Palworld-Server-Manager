"""Opens packed files from outside, and refuses those that are built to do harm when they are unpacked."""

from __future__ import annotations

import re
import stat
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from . import AirlockError

CHUNK = 1024 * 1024
# Words and numbers pack well, but not a thousand times. That is only made to fill a drive.
MOST_TIMES = 200
# Something this small can be packed as tightly as it likes.
SMALL = 4 * 1024 * 1024
_RESERVED = re.compile(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\.|$)")


@dataclass(frozen=True, slots=True)
class Limits:
    """How much a packed file may hold."""

    intFiles: int
    intBytes: int


def contents(filAll: zipfile.ZipFile, objLimits: Limits, fncKnown: Callable[[str], bool]) -> dict[str, zipfile.ZipInfo]:
    """Everything in a packed file. Raises AirlockError when a single thing in it is not as it should be.

    `fncKnown` says if a name belongs there. One that does not belong is a reason to refuse all of it, because somebody
    put it there.
    """
    dicFound: dict[str, zipfile.ZipInfo] = {}
    lstAll = [objOne for objOne in filAll.infolist() if not objOne.is_dir()]
    if len(filAll.infolist()) > objLimits.intFiles:
        raise AirlockError("There are too many files in this one.")
    for objOne in lstAll:
        strName = objOne.filename
        # Zero bytes and turned slashes are how a file gets two names: one for the check and one for the drive.
        if objOne.orig_filename != strName or not _plain(strName) or not fncKnown(strName):
            raise AirlockError(f"There is something in this file that does not belong there: {strName[:80]!r}")
        if strName.casefold() in {strOne.casefold() for strOne in dicFound}:
            raise AirlockError("Two files in this one have the same name.")
        if objOne.flag_bits & 0x1:
            raise AirlockError("This file needs a password. Unlock it first.")
        if stat.S_IFMT(objOne.external_attr >> 16) not in (0, stat.S_IFREG):
            raise AirlockError("There is a link in this file, which could lead anywhere.")
        if objOne.file_size > SMALL and objOne.file_size > objOne.compress_size * MOST_TIMES:
            raise AirlockError("This file would become far too large when it is opened.")
        dicFound[strName] = objOne
    if sum(objOne.file_size for objOne in lstAll) > objLimits.intBytes:
        raise AirlockError("This file would become far too large when it is opened.")
    return dicFound


def _plain(strName: str) -> bool:
    """Says if a name stays inside the folder and means the same on every system."""
    lstParts = strName.split("/")
    return (
        strName.isprintable()
        and not set(strName) & set('\\:*?"<>|')
        and all(strPart and strPart == strPart.strip(" .") and not _RESERVED.match(strPart) for strPart in lstParts)
    )


def take_out(filAll: zipfile.ZipFile, objOne: zipfile.ZipInfo, pthTo: Path) -> None:
    """Unpacks one file. What it says about its size is not believed, the bytes are counted."""
    intSeen = 0
    with filAll.open(objOne) as filFrom, pthTo.open("xb") as filTo:
        while bytPiece := filFrom.read(CHUNK):
            intSeen += len(bytPiece)
            if intSeen > objOne.file_size:
                raise AirlockError("This file would become far too large when it is opened.")
            filTo.write(bytPiece)
