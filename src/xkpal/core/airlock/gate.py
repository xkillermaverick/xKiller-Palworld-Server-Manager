"""The way in. Everything from outside goes through one of these before the app keeps it."""

from __future__ import annotations

import contextlib
import json
import secrets
import shutil
import time
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from ..files import PRIVATE
from . import AirlockError, films, kinds, pictures, redraw

MOST_PICTURE = 64 * 1024 * 1024
MOST_FILM = 1024**3
DEEPEST = 12
# Seconds after which a closed folder was forgotten and is not in use.
_STALE = 86400


@dataclass(slots=True)
class Checked:
    """A picture or video that may be used, and what was done to it."""

    pthFile: Path
    strEnding: str
    # What was found and taken out, in words for the user.
    lstDone: list[str] = field(default_factory=list)


@contextmanager
def closed(pthWork: Path) -> Iterator[Path]:
    """A folder only this user can open. It is gone afterwards, with everything in it."""
    # One from before is only still there when the app was ended in the middle of a check.
    for pthOld in pthWork.glob("airlock-*"):
        with contextlib.suppress(OSError):
            if time.time() - pthOld.stat().st_mtime > _STALE:
                shutil.rmtree(pthOld, ignore_errors=True)
    pthFolder = pthWork / f"airlock-{secrets.token_hex(8)}"
    pthFolder.mkdir(PRIVATE, parents=True)
    try:
        yield pthFolder
    finally:
        shutil.rmtree(pthFolder, ignore_errors=True)


def bring(pthSource: Path, pthFolder: Path, intMost: int) -> Path:
    """Copies a file into the closed folder, so nobody can swap it between the check and its use."""
    pthCopy = pthFolder / secrets.token_hex(8)
    intSeen = 0
    try:
        with pthSource.open("rb") as filFrom, pthCopy.open("xb") as filTo:
            while bytPiece := filFrom.read(1024 * 1024):
                intSeen += len(bytPiece)
                if intSeen > intMost:
                    raise AirlockError("This file is too large.")
                filTo.write(bytPiece)
    except OSError as excError:
        raise AirlockError(f"The file could not be read: {excError.strerror or excError}") from excError
    return pthCopy


def picture_or_film(pthFile: Path, *, blnRedraw: bool = True) -> Checked:
    """Checks and cleans a picture or a video in the closed folder. Raises AirlockError when it cannot be used."""
    with pthFile.open("rb") as filOne:
        bytFirst = filOne.read(kinds.FIRST)
    strEnding = kinds.of(bytFirst)
    if not strEnding:
        raise AirlockError(
            "This is a HEIC picture. Save it as JPEG first."
            if kinds.from_phone(bytFirst)
            else "This is not a PNG, JPEG, WebP, GIF or AVIF picture, or a WebM or MP4 video."
        )
    intSize = pthFile.stat().st_size
    if strEnding in kinds.FILMS:
        if intSize > MOST_FILM:
            raise AirlockError("This file is too large.")
        blnNotes = films.clean(pthFile, strEnding)
        return Checked(pthFile, strEnding, ["Hidden details removed"] if blnNotes else [])
    if intSize > MOST_PICTURE:
        raise AirlockError("This file is too large.")
    bytBefore = pthFile.read_bytes()
    bytAfter = pictures.clean(bytBefore, strEnding)
    objChecked = Checked(pthFile, strEnding, ["Hidden details removed"] if len(bytAfter) < len(bytBefore) else [])
    pthFile.write_bytes(bytAfter)
    if blnRedraw and redraw.can(strEnding) and not pictures.moves(bytAfter, strEnding):
        pthNew = pthFile.with_name(f"{pthFile.name}-new{strEnding}")
        if redraw.redraw(pthFile, pthNew):
            pthNew.replace(pthFile)
            objChecked.lstDone.append("Picture redrawn")
    return objChecked


def words(bytData: bytes, intMost: int) -> Any:
    """Reads a file with words and numbers. Raises AirlockError when it is too large, too deep or not readable."""
    if len(bytData) > intMost:
        raise AirlockError("This file is too large.")
    try:
        varAll = json.loads(bytData.decode("utf-8-sig"), parse_constant=_no_number)
    except (ValueError, RecursionError) as excError:
        raise AirlockError("This file cannot be read.") from excError
    if _deep(varAll) > DEEPEST * 2:
        raise AirlockError("This file cannot be read.")
    return varAll


def _no_number(strWord: str) -> float:
    """Infinity and the like are not numbers anybody needs here, and break what counts with them."""
    raise ValueError(strWord)


def _deep(varAll: Any) -> int:
    """How many groups lie inside each other."""
    intDeep, lstLevel = 0, [varAll]
    while lstLevel:
        intDeep += 1
        lstNext: list[Any] = []
        for varOne in lstLevel:
            with contextlib.suppress(AttributeError):
                varOne = list(varOne.values())
            if isinstance(varOne, list):
                lstNext += varOne
        lstLevel = lstNext
    return intDeep
