"""Remembers what this app itself changed, so that the protection watch never suspects its own app.

The notes are in a file beside the settings. A service and a window of this app share them, and they are still there
after the app was closed. Somebody with all rights on this computer can change the notes too. They are meant to notice
what a mod, another program or a stranger with a stolen password did, not to stop the owner of the computer.
"""

from __future__ import annotations

import contextlib
import hashlib
import threading
from pathlib import Path
from typing import Any

from . import files

_NAME = "own-work.json"
# The app's own files that hold rights, passwords and choices, seen from the folder with its files.
OWN = ("settings.json", "secrets.json", "linked.json", "site/people.json", "site/managers.json")
SETTINGS, WORLD, PLUGINS = "settings", "world", "plugins"
# What changes when the app writes one of the server's files.
_MEANS = {
    "PalWorldSettings.ini": SETTINGS,
    "Engine.ini": SETTINGS,
    "Config.json": SETTINGS,
    "GameUserSettings.ini": WORLD,
}
_OWN_NAMES = frozenset(strFile.rpartition("/")[2] for strFile in OWN)
# Of what the app deleted, only the last ones are needed.
_MOST_REMOVED = 500

_lckNotes = threading.RLock()
# The folders with files of this app that are in use. Nearly always one.
_lstRoots: list[Path] = []


def keep_for(pthRoot: Path) -> None:
    """Begins to take notes for one folder with files of this app."""
    with _lckNotes:
        if pthRoot not in _lstRoots:
            _lstRoots.append(pthRoot)


def _read(pthRoot: Path) -> dict[str, Any]:
    """The notes for one folder. Damaged ones count as none."""
    varRaw = files.read_json(pthRoot / _NAME)
    dicRaw = varRaw if isinstance(varRaw, dict) else {}
    dicFiles, dicTurns, lstRemoved = dicRaw.get("files"), dicRaw.get("turns"), dicRaw.get("removed")
    return {
        "files": dicFiles if isinstance(dicFiles, dict) else {},
        "turns": dicTurns if isinstance(dicTurns, dict) else {},
        "removed": lstRemoved if isinstance(lstRemoved, list) else [],
    }


def _write(pthRoot: Path, dicNotes: dict[str, Any]) -> None:
    """Keeps the notes. Without them the watch only asks once too often, so a full disk is no reason to stop."""
    with contextlib.suppress(OSError):
        files.write_json(pthRoot / _NAME, dicNotes, blnPrivate=True)


def turned(strWhat: str) -> None:
    """The app changes the server's settings, its world or the plug-ins now. Say it before and after the change."""
    with _lckNotes:
        for pthRoot in _lstRoots:
            if pthRoot.is_dir():
                dicNotes = _read(pthRoot)
                dicNotes["turns"][strWhat] = int(dicNotes["turns"].get(strWhat, 0)) + 1
                _write(pthRoot, dicNotes)


def removed(*varThings: Path | str) -> None:
    """The app takes these away: backups it deletes, and bans it lifts."""
    if not varThings:
        return
    with _lckNotes:
        for pthRoot in _lstRoots:
            if pthRoot.is_dir():
                dicNotes = _read(pthRoot)
                dicNotes["removed"] = [*dicNotes["removed"], *map(str, varThings)][-_MOST_REMOVED:]
                _write(pthRoot, dicNotes)


def _before(pthFile: Path) -> None:
    """A file is about to be written."""
    if strWhat := _MEANS.get(pthFile.name):
        turned(strWhat)


def _after(pthFile: Path, bytData: bytes) -> None:
    """A file was written."""
    if strWhat := _MEANS.get(pthFile.name):
        turned(strWhat)
    if pthFile.name not in _OWN_NAMES:
        return
    with _lckNotes:
        for pthRoot in _lstRoots:
            if pthFile.is_relative_to(pthRoot) and (strFile := pthFile.relative_to(pthRoot).as_posix()) in OWN:
                dicNotes = _read(pthRoot)
                dicNotes["files"][strFile] = hashlib.sha256(bytData).hexdigest()
                _write(pthRoot, dicNotes)


class Notes:
    """The notes for one folder, as they are at this moment."""

    def __init__(self, pthRoot: Path) -> None:
        """Reads them."""
        with _lckNotes:
            self._dicNotes = _read(pthRoot)
        self._setRemoved = {str(varThing).casefold() for varThing in self._dicNotes["removed"]}

    def turn(self, strWhat: str) -> int:
        """How often the app changed this so far. A higher number than last time means that it was the app."""
        return int(self._dicNotes["turns"].get(strWhat, 0))

    def written(self, strFile: str) -> str:
        """The fingerprint of one of the app's own files, as the app wrote it last."""
        return str(self._dicNotes["files"].get(strFile, ""))

    def took_away(self, varThing: Path | str) -> bool:
        """Says if the app itself took this away."""
        return str(varThing).casefold() in self._setRemoved


files.tell_about_writing(_before, _after)
