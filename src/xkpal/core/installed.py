"""What the installer was told, for a computer that is set up without anybody in front of it.

    xKiller-Palworld-Manager-3.7.0-windows-x64-setup.exe /VERYSILENT /AGREE=yes /DEFAULTS="interface.theme=dark;piece_update.python=own"

``/AGREE=yes``: whoever installs the app accepts the agreement for everybody who uses this computer, so the app does not
ask. ``/DEFAULTS``: the settings a person starts with, under the names they have in settings.json. They count once, while
that person has no settings yet, and can be changed like all others. A value that no setting takes is left out.

The installer writes ``agreed.txt`` and ``defaults.txt`` beside the program. On Linux, the installer with every program
of the clan writes one file for all of them: /etc/xkiller-clan.conf, or settings.conf in ~/.local/share/xkiller-clan.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any

from .paths import finished_folder

NAME, AGREED = "xKiller Palworld Server Manager:", "agree palworld:"


def _read(pthFile: Path) -> str:
    """The text of a small file, or nothing."""
    try:
        return pthFile.read_text(encoding="utf-8-sig").strip()
    except (OSError, ValueError):
        return ""


def _shared(strStart: str) -> str:
    """What the file for all programs on Linux says behind this beginning of a line. The one of the whole computer counts first."""
    if sys.platform != "linux":
        return ""
    pthOwn = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local/share") / "xkiller-clan/settings.conf"
    for pthFile in (Path("/etc/xkiller-clan.conf"), pthOwn):
        for strLine in _read(pthFile).splitlines():
            if strLine.casefold().startswith(strStart.casefold()):
                return strLine[len(strStart) :].strip()
    return ""


def accepted() -> str:
    """What is written down about the agreement: its number and who accepted it, a star for everybody. Or nothing."""
    pthTop = finished_folder()
    if pthTop is None:
        return ""
    return _read(pthTop / "agreed.txt") or (f"{strNumber} *" if (strNumber := _shared(AGREED)) else "")


def words() -> str:
    """The settings to start with, as they were written."""
    pthTop = finished_folder()
    if pthTop is None:
        return ""
    return _read(pthTop / "defaults.txt") or _shared(NAME)


def defaults(strWords: str | None = None) -> dict[str, Any]:
    """The same as groups of values, the way settings.json has them."""
    dicAll: dict[str, Any] = {}
    for strOne in (words() if strWords is None else strWords).split(";"):
        strPath, strMark, strValue = (strPart.strip() for strPart in strOne.partition("="))
        if not strMark or not strPath:
            continue
        *lstGroups, strLast = strPath.split(".")
        dicHere = dicAll
        for strGroup in lstGroups:
            varNext = dicHere.setdefault(strGroup, {})
            if not isinstance(varNext, dict):
                break
            dicHere = varNext
        else:
            dicHere[strLast] = strValue
    return dicAll
