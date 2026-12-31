"""Small file helpers that never leave a half-written file behind."""

from __future__ import annotations

import contextlib
import errno
import hashlib
import json
import lzma
import os
import re
import shutil
import stat
import tempfile
import time
import zipfile
import zlib
from collections.abc import Callable, Iterator
from dataclasses import fields
from pathlib import Path
from typing import Any

# For folders inside one that is closed already. Windows takes over the rules of the folder around them, which lets a
# service of this app in as well. With 0o700 it would make a folder that only its maker can open.
PRIVATE = 0o777 if os.name == "nt" else 0o700

# What a new file may be used for: only by this user, or by the group the server is shared with too.
# The mask is what the computer takes away from files that other programs make. None means it was not touched.
_dicNewFile: dict[str, int | None] = {"mode": 0o600, "mask": None}


# Who wants to know that a file is written: one is asked before, the other told after.
_lstBefore: list[Callable[[Path], None]] = []
_lstAfter: list[Callable[[Path, bytes], None]] = []


def tell_about_writing(fncBefore: Callable[[Path], None], fncAfter: Callable[[Path, bytes], None]) -> None:
    """Calls these around everything that is written from now on."""
    _lstBefore.append(fncBefore)
    _lstAfter.append(fncAfter)


def share_new_files(blnShared: bool) -> None:
    """Lets a group use the files that are made from now on, or keeps them to this user."""
    _dicNewFile["mode"] = 0o660 if blnShared else 0o600
    if os.name != "posix":
        return
    # Also for what the server and SteamCMD make, because they take this over from the app.
    if blnShared and _dicNewFile["mask"] is None:
        _dicNewFile["mask"] = os.umask(0o007)
    elif not blnShared and _dicNewFile["mask"] is not None:
        os.umask(_dicNewFile["mask"])
        _dicNewFile["mask"] = None


def write_atomic(pthLocation: Path, bytData: bytes, *, blnPrivate: bool = False) -> None:
    """Write to a temporary neighbour, flush it to disk, then swap it in."""
    for fncBefore in _lstBefore:
        fncBefore(pthLocation)
    pthLocation.parent.mkdir(parents=True, exist_ok=True)
    intHandle, strName = tempfile.mkstemp(prefix=f".{pthLocation.name}.", suffix=".tmp", dir=pthLocation.parent)
    pthTemporary = Path(strName)
    try:
        with os.fdopen(intHandle, "wb") as filStream:
            filStream.write(bytData)
            filStream.flush()
            os.fsync(filStream.fileno())
        if not blnPrivate:
            with contextlib.suppress(OSError):
                # A file that was there keeps its permissions. New ones can hold passwords, so they start closed.
                pthTemporary.chmod(_mode_of(pthLocation) or _dicNewFile["mode"] or 0o600)
        replace_with_retry(pthTemporary, pthLocation)
    except BaseException:
        with contextlib.suppress(OSError):
            pthTemporary.unlink()
        raise
    for fncAfter in _lstAfter:
        fncAfter(pthLocation, bytData)


def _mode_of(pthLocation: Path) -> int:
    """What a file may be used for now, always with the right to change it. Zero when there is no such file."""
    try:
        return stat.S_IMODE(pthLocation.stat().st_mode) & 0o777 | 0o600
    except OSError:
        return 0


def replace_with_retry(pthSource: Path, pthTarget: Path, intAttempts: int = 6) -> None:
    """Antivirus and indexers hold files open briefly on Windows, so try again."""
    for intAttempt in range(intAttempts):
        try:
            os.replace(pthSource, pthTarget)
            return
        except PermissionError:
            if intAttempt == intAttempts - 1:
                raise
            time.sleep(0.05 * 2**intAttempt)


def write_json(pthLocation: Path, varValue: Any, *, blnPrivate: bool = False) -> None:
    """Writes a value as readable JSON, in one step."""
    strText = json.dumps(varValue, indent=2, ensure_ascii=False)
    write_atomic(pthLocation, strText.encode("utf-8"), blnPrivate=blnPrivate)


def read_json(pthLocation: Path) -> Any | None:
    """Return the parsed file, or None when it is missing or damaged."""
    try:
        return json.loads(pthLocation.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError, RecursionError):
        return None


@contextlib.contextmanager
def open_zip(pthZip: Path) -> Iterator[zipfile.ZipFile]:
    """Opens a packed file for reading. However it is damaged, that always ends as the same mistake: BadZipFile."""
    try:
        with zipfile.ZipFile(pthZip) as filAll:
            yield filAll
    except (zlib.error, lzma.LZMAError, EOFError, RuntimeError) as excError:
        # For a password or an unknown way of packing Python only knows these two. Others are this app's own mistakes.
        if isinstance(excError, RuntimeError) and type(excError) not in (RuntimeError, NotImplementedError):
            raise
        raise zipfile.BadZipFile("damaged") from excError


def plain_name(strName: str) -> str:
    """The name a value has in a saved file: intWarnMinutes becomes warn_minutes.

    Files stay readable this way, and a variable can get another prefix without losing what people saved.
    """
    return re.sub(r"(?<!^)(?=[A-Z])", "_", re.sub(r"^[a-z]{3}(?=[A-Z])", "", strName)).lower()


def to_row(objValue: Any) -> dict[str, Any]:
    """Turns an object with simple values into a dictionary to save."""
    return {plain_name(objItem.name): getattr(objValue, objItem.name) for objItem in fields(objValue)}


def from_row[T](cls: type[T], dicRow: Any) -> T:
    """Makes the object again. Raises TypeError when something it needs is missing."""
    if not isinstance(dicRow, dict):
        raise TypeError("expected a group of values")
    dicNames = {plain_name(objItem.name): objItem.name for objItem in fields(cls)}  # type: ignore[arg-type]
    return cls(**{dicNames[strKey]: varValue for strKey, varValue in dicRow.items() if strKey in dicNames})


def folder_size(pthFolder: Path) -> int:
    """The size of a folder with everything in it."""
    intTotal = 0
    lstStack = [pthFolder]
    while lstStack:
        pthCurrent = lstStack.pop()
        try:
            with os.scandir(pthCurrent) as objEntries:
                for objEntry in objEntries:
                    try:
                        if objEntry.is_dir(follow_symlinks=False):
                            lstStack.append(Path(objEntry.path))
                        else:
                            intTotal += objEntry.stat(follow_symlinks=False).st_size
                    except OSError:
                        continue
        except OSError:
            continue
    return intTotal


def remove_tree(pthFolder: Path) -> None:
    """Deletes a folder with everything in it. One that is not there is fine."""
    if pthFolder.is_symlink():
        pthFolder.unlink()
    elif pthFolder.exists():
        shutil.rmtree(pthFolder)


def fingerprint(pthFile: Path) -> str:
    """The SHA-256 of a file, which is the same everywhere for the same content."""
    with pthFile.open("rb") as filStream:
        return hashlib.file_digest(filStream, "sha256").hexdigest()


def move_file(pthSource: Path, pthTarget: Path) -> None:
    """Moves a file, also to another drive."""
    pthTarget.parent.mkdir(parents=True, exist_ok=True)
    try:
        pthSource.replace(pthTarget)
    except OSError as excError:
        if excError.errno != errno.EXDEV and getattr(excError, "winerror", 0) != 17:
            raise
        shutil.move(pthSource, pthTarget)
