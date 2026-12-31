"""Saves what can still be read of a damaged backup, or of a zip with a world, as a new one. The damaged one stays.

The table at the end of a zip is the first thing that is missing when a copy was cut off. So it is not used here: the file is
read from its beginning, and every part in it is taken that is whole.
"""

from __future__ import annotations

import contextlib
import json
import mmap
import shutil
import struct
import zipfile
import zlib
from collections.abc import Callable, Iterator
from datetime import datetime
from pathlib import Path, PurePosixPath

from . import backup
from .backup import MANIFEST, MENDED, Backup, BackupError
from .files import replace_with_retry
from .tasks import Task
from .worlds.sources import part_of_world

LEVEL = "world/Level.sav"
_MARK = b"PK\x03\x04"
# What stands before each part: the way it is packed, its checksum, both sizes, and how long its name and its extras are.
_HEAD = struct.Struct("<4s2xHH4xIIIHH")
# Larger than any file of a world. A size above it is damage too.
_LARGEST = 4 * 1024**3
# Stands in place of a size that is written somewhere else.
_ELSEWHERE = 0xFFFFFFFF
_STEP = 1 << 16


def _of_backup(strName: str) -> bool:
    """Says if this belongs to a backup of the app."""
    return strName == MANIFEST or strName.startswith(("world/", "config/"))


def _parts(bytAll: mmap.mmap, fncWanted: Callable[[str], bool]) -> Iterator[tuple[str, bytes | None]]:
    """Every wanted part of a zip in its order: the name, and what is in it, or nothing when it cannot be read."""
    intAt = bytAll.find(_MARK)
    while 0 <= intAt <= len(bytAll) - _HEAD.size:
        _bytMark, intFlags, intPacked, intSum, intSmall, intWhole, intName, intExtra = _HEAD.unpack_from(bytAll, intAt)
        intFrom = intAt + _HEAD.size + intName + intExtra
        strName = bytAll[intAt + _HEAD.size : intAt + _HEAD.size + intName].decode("utf-8", "replace")
        intAt += len(_MARK)
        # The same four letters can stand anywhere inside a packed file.
        if fncWanted(strName):
            bytData = None
            if intFlags & 1:
                pass
            elif intFlags & 8 or _ELSEWHERE in (intSmall, intWhole):
                bytData, intSmall = _until_its_end(bytAll, intFrom, None if intFlags & 8 else intSum, intPacked)
            elif intWhole <= _LARGEST and intFrom + intSmall <= len(bytAll):
                bytData = _whole(bytAll[intFrom : intFrom + intSmall], intPacked, intSum, intWhole)
            if bytData is not None:
                intAt = intFrom + intSmall
            yield strName, bytData
        intAt = bytAll.find(_MARK, intAt)


def _whole(bytSmall: bytes, intPacked: int, intSum: int, intWhole: int) -> bytes | None:
    """Unpacks one part. Nothing when it is not exactly what was packed."""
    bytData = bytSmall
    if intPacked == zipfile.ZIP_DEFLATED:
        try:
            bytData = zlib.decompressobj(-15).decompress(bytSmall, intWhole + 1)
        except zlib.error:
            return None
    return bytData if len(bytData) == intWhole and zlib.crc32(bytData) == intSum else None


def _until_its_end(bytAll: mmap.mmap, intFrom: int, intSum: int | None, intPacked: int) -> tuple[bytes | None, int]:
    """Unpacks a part whose size is not in front of it, and says how long it was. Without a sum, it stands behind it."""
    if intPacked != zipfile.ZIP_DEFLATED:
        return None, 0
    objOpen, bytData, intAt = zlib.decompressobj(-15), bytearray(), intFrom
    try:
        while not objOpen.eof and intAt < len(bytAll) and len(bytData) <= _LARGEST:
            bytData += objOpen.decompress(bytAll[intAt : intAt + _STEP])
            intAt += _STEP
    except zlib.error:
        return None, 0
    if not objOpen.eof:
        return None, 0
    intEnd = min(intAt, len(bytAll)) - len(objOpen.unused_data)
    if intSum is None:
        intAt = intEnd + 4 * (bytAll[intEnd : intEnd + 4] == b"PK\x07\x08")
        intSum = int.from_bytes(bytAll[intAt : intAt + 4], "little")
    return (bytes(bytData) if zlib.crc32(bytData) == intSum else None), intEnd - intFrom


def rescue(pthDamaged: Path) -> tuple[Path, list[str], bool]:
    """Saves the rest of a zip with a world beside it, for a zip that is no backup of the app. Says what ``mend`` says."""
    intNumber = 1
    while (pthNew := pthDamaged.with_name(f"{pthDamaged.stem} ({intNumber}).zip")).exists():
        intNumber += 1
    pthPartial = pthNew.with_suffix(".partial")
    setGood: set[str] = set()
    lstLost: list[str] = []
    try:
        with (
            pthDamaged.open("rb") as filOld,
            mmap.mmap(filOld.fileno(), 0, access=mmap.ACCESS_READ) as bytAll,
            zipfile.ZipFile(pthPartial, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as filNew,
        ):
            for strName, bytData in _parts(bytAll, part_of_world):
                if bytData is None:
                    lstLost.append(strName)
                elif strName not in setGood:
                    backup.safe_name(strName.replace("\\", "/"))
                    filNew.writestr(strName, bytData)
                    setGood.add(strName)
        if not any(PurePosixPath(strName).name.lower() == "level.sav" for strName in setGood):
            raise BackupError("The world itself can no longer be read in this zip, so nothing was saved.")
        replace_with_retry(pthPartial, pthNew)
    except (OSError, ValueError) as excError:
        raise BackupError(f"The zip could not be written: {excError}") from excError
    finally:
        with contextlib.suppress(OSError):
            pthPartial.unlink()
    lstGone = [strName for strName in lstLost if strName not in setGood]
    return pthNew, lstGone, not zipfile.is_zipfile(pthDamaged)


def lost_words(lstLost: list[str], blnCut: bool) -> str:
    """What is gone, in words. Names of files are said, because they are all that is known about it."""
    lstWords = [f"Lost: {', '.join(lstLost)}."] if lstLost else []
    if blnCut:
        lstWords.append("Its end was missing, so more may be lost.")
    return " ".join(lstWords) or "Everything in it could still be read."


def mend(pthDamaged: Path, strWorldId: str, objTask: Task) -> tuple[Backup, list[str], bool]:
    """Makes the new backup. Says what is lost too, and if the end was missing, with names that nobody knows.

    ``strWorldId`` counts when the old one can no longer say which world it is of.
    """
    tupIs = backup.read_name(pthDamaged.name)
    dtmMade = datetime.fromtimestamp(tupIs[0] if tupIs else pthDamaged.stat().st_mtime)
    intNumber = 1
    while (pthNew := pthDamaged.with_name(f"palworld-{dtmMade:%Y%m%d-%H%M%S}-{intNumber}-{MENDED}.zip")).exists():
        intNumber += 1
    pthPartial = pthNew.with_suffix(".partial")
    setGood: set[str] = set()
    lstLost: list[str] = []
    dicDetails = {"format": 1, "world": strWorldId, "made": dtmMade.isoformat(timespec="seconds")}
    try:
        pthFolder = pthDamaged.parent
        if shutil.disk_usage(pthFolder).free < pthDamaged.stat().st_size + 256 * 1024**2:
            raise BackupError(f"There is not enough free space in {pthFolder} for a backup.")
        with (
            pthDamaged.open("rb") as filOld,
            mmap.mmap(filOld.fileno(), 0, access=mmap.ACCESS_READ) as bytAll,
            zipfile.ZipFile(pthPartial, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as filNew,
        ):
            for strName, bytData in _parts(bytAll, _of_backup):
                objTask.check()
                if bytData is None:
                    lstLost.append(strName)
                elif strName == MANIFEST:
                    with contextlib.suppress(ValueError, TypeError):
                        dicDetails |= json.loads(bytData)
                    setGood.add(strName)
                elif strName not in setGood:
                    backup.safe_name(strName)
                    filNew.writestr(strName, bytData)
                    setGood.add(strName)
            if LEVEL not in setGood:
                raise BackupError("The world itself can no longer be read in this backup, so nothing was saved.")
            filNew.writestr(MANIFEST, json.dumps({**dicDetails, "reason": MENDED, "lost": lstLost}, indent=2))
        backup.check(pthPartial)
        replace_with_retry(pthPartial, pthNew)
    except (OSError, ValueError) as excError:
        raise BackupError(f"The backup could not be written: {excError}") from excError
    finally:
        with contextlib.suppress(OSError):
            pthPartial.unlink()
    lstGone = [strName.partition("/")[2] or strName for strName in lstLost if strName not in setGood]
    objNew = Backup(pthNew, dtmMade.timestamp() + intNumber / 1000, MENDED, pthNew.stat().st_size)
    return objNew, lstGone, MANIFEST not in setGood
