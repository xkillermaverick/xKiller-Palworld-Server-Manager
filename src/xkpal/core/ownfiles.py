"""Says if this copy of the app is as it was published.

Every release has a list with a fingerprint of each of its files, ``assets/files.json``, made by ``tools/build_app.py``. The
app compares itself with it and says what is different. That finds damage, a half finished update, and changes by hand.

The license allows changing the app, so nothing stops working. With activation on, the website hears of it, and its owner
decides. This cannot find somebody who hides it: whoever can change the app can also change this file.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from .files import read_json
from .paths import asset

LIST = "files.json"
# Made while the app runs, or by the system.
_LEFT_OUT = {"__pycache__", ".DS_Store", "Thumbs.db", "desktop.ini"}


@dataclass(frozen=True, slots=True)
class Look:
    """What came out of comparing."""

    # A copy of the source has no list, and there is nothing to compare.
    blnPublished: bool = False
    # Every file that is different, missing or new, with its place in the app.
    tupChanged: tuple[str, ...] = ()
    # One fingerprint for all files together, as they are now. Every untouched copy of a version has the same.
    strSeal: str = ""


def fingerprint(pthFile: Path) -> str:
    """The SHA-256 of a file. Windows and git can change the ends of lines in a text, which is no difference here."""
    return hashlib.sha256(pthFile.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def fingerprints(pthApp: Path) -> dict[str, str]:
    """Every file of the app with its fingerprint, except the list itself."""
    return {
        strName: fingerprint(pthFile)
        for pthFile in sorted(pthApp.rglob("*"))
        if pthFile.is_file()
        and not _LEFT_OUT & set(pthFile.relative_to(pthApp).parts)
        and (strName := pthFile.relative_to(pthApp).as_posix()) != f"assets/{LIST}"
    }


def seal(dicFiles: dict[str, str]) -> str:
    """One fingerprint for a whole list."""
    return hashlib.sha256(json.dumps(sorted(dicFiles.items()), separators=(",", ":")).encode()).hexdigest()


def look(pthList: Path | None = None) -> Look:
    """Compares this app with its list, which takes less than a second."""
    pthList = pthList or asset(LIST)
    varListed = read_json(pthList)
    if not isinstance(varListed, dict):
        return Look()
    try:
        dicNow = fingerprints(pthList.parent.parent)
    except OSError:
        # A file that cannot be read now, for example during an update, says nothing about a change.
        return Look()
    return Look(True, tuple(sorted(_different(varListed, dicNow))), seal(dicNow))


def _different(dicListed: dict[str, str], dicNow: dict[str, str]) -> Iterable[str]:
    """The names that are not the same in both."""
    return (strName for strName in dicListed.keys() | dicNow.keys() if dicListed.get(strName) != dicNow.get(strName))
