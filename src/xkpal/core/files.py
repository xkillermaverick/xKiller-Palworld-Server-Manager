"""Small file helpers that never leave a half-written file behind."""

from __future__ import annotations

import contextlib
import json
import os
import re
import tempfile
import time
from dataclasses import fields
from pathlib import Path
from typing import Any


def write_atomic(pthLocation: Path, bytData: bytes, *, blnPrivate: bool = False) -> None:
    """Write to a temporary neighbour, flush it to disk, then swap it in."""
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
                pthTemporary.chmod(0o644)
        replace_with_retry(pthTemporary, pthLocation)
    except BaseException:
        with contextlib.suppress(OSError):
            pthTemporary.unlink()
        raise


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
    except (OSError, ValueError):
        return None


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
