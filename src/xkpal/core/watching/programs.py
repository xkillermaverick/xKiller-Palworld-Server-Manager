"""Keeps the fingerprints of the program files in the server's folder, and notices when one is not what it was.

The same is done for the program files of this app itself, with another list.
"""

from __future__ import annotations

import contextlib
import hashlib
import os
import threading
import time
from collections.abc import Collection, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import psutil

from ..files import fingerprint, from_row, read_json, to_row, write_json
from ..layout import COPY_FOLDER

ENDINGS = (".exe", ".dll", ".so", ".sh", ".bat", ".cmd", ".lua", ".pak", ".utoc", ".ucas")
# Which endings the list above has. A record made with fewer learns the new ones without a word.
_KINDS = 2
_SINCE_TWO = (".lua", ".pak", ".utoc", ".ucas")
# What this app itself consists of.
APP_ENDINGS = (".exe", ".dll", ".so", ".dylib", ".pyd", ".py", ".sh", ".bat", ".js", ".html")
# The game's own packages have many gigabytes. Of a file above this size only parts are read.
_WHOLE = 64 * 1024**2
_PIECE, _PIECES = 256 * 1024, 64
PARTLY = "parts:"
# The server's own folder for worlds and settings, what Steam puts beside a download, older versions that do not run, and
# the copy an update is tested on. Only in these places: a folder of the same name inside a mod is looked at.
_SKIPPED = frozenset({"pal/saved", "steamapps", "kept-versions", COPY_FOLDER})
# Programs the server starts by itself: its console window, and what sends a crash report.
_OWN = ("palserver", "crashreportclient", "conhost", "openconsole", "werfault", "wermgr", "crashpad_handler", "xdg-user-dir")
CHANGED, NEW, GONE = "changed", "new", "gone"


@dataclass(slots=True)
class Mark:
    """What one program file looked like."""

    strPrint: str
    intSize: int
    intTime: int
    # What brought it: an add-on or a mod with its version, or Steam with the number of its build.
    strFrom: str


@dataclass(slots=True)
class Change:
    """One file that is not what it was, until somebody says that this is fine."""

    strFile: str
    strWhat: str
    strPrint: str = ""
    dblAt: float = field(default_factory=time.time)


@dataclass(slots=True)
class Known:
    """Everything that is remembered about one server."""

    strServer: str = ""
    strBuild: str = ""
    dicMarks: dict[str, Mark] = field(default_factory=dict)
    lstChanges: list[Change] = field(default_factory=list)
    # Mods that were there, and programs the user said the server may start.
    lstMods: list[str] = field(default_factory=list)
    # The first look only learns which mods there are.
    blnLooked: bool = False
    lstStarted: list[str] = field(default_factory=list)
    # Which endings were looked at. Records from before that was written down have the first ones.
    intKinds: int = 1


def files(pthRoot: Path, tupEndings: tuple[str, ...] = ENDINGS, setSkipped: Collection[str] = _SKIPPED) -> Iterator[Path]:
    """The program files in a folder. Links are not followed, so nothing outside is read.

    setSkipped has the folders to leave out, in small letters and seen from pthRoot.
    """
    for strFolder, lstFolders, lstFiles in os.walk(pthRoot):
        strInside = Path(strFolder).relative_to(pthRoot).as_posix().lower()
        strStart = "" if strInside == "." else f"{strInside}/"
        lstFolders[:] = [strName for strName in lstFolders if strStart + strName.lower() not in setSkipped]
        for strName in lstFiles:
            pthFile = Path(strFolder, strName)
            if strName.lower().endswith(tupEndings) and not pthFile.is_symlink():
                yield pthFile


def print_of(pthFile: Path, intSize: int) -> str:
    """The fingerprint of a file. Of a very large one only the beginning, the end and parts in between are read."""
    if intSize <= _WHOLE:
        return fingerprint(pthFile)
    objHash = hashlib.sha256(str(intSize).encode())
    with pthFile.open("rb") as filOpen:
        for intPart in range(_PIECES):
            filOpen.seek((intSize - _PIECE) * intPart // (_PIECES - 1))
            objHash.update(filOpen.read(_PIECE))
    return PARTLY + objHash.hexdigest()


def started(prcServer: psutil.Process) -> list[str]:
    """The programs a server started that are not part of it. Mods and intruders do that, the server does not."""
    lstNames = []
    with contextlib.suppress(psutil.Error, OSError):
        for prcOther in prcServer.children(recursive=True):
            with contextlib.suppress(psutil.Error, OSError):
                if not prcOther.name().lower().startswith(_OWN):
                    lstNames.append(prcOther.name())
    return list(dict.fromkeys(lstNames))


class Programs:
    """The list of fingerprints for one server, in a file beside the settings."""

    def __init__(
        self, pthRecords: Path, tupEndings: tuple[str, ...] = ENDINGS, setSkipped: Collection[str] = _SKIPPED
    ) -> None:
        """Keeps the list in pthRecords. What counts as a program, and which folders do not, can be chosen."""
        self._pthRecords = pthRecords
        self._tupEndings, self._setSkipped = tupEndings, setSkipped
        self._lckRecords = threading.RLock()

    def known(self) -> Known:
        """What is remembered. A file that cannot be read counts as nothing."""
        varRaw = read_json(self._pthRecords)
        if not isinstance(varRaw, dict):
            return Known()
        try:
            objKnown = from_row(Known, varRaw)
            objKnown.dicMarks = {strFile: from_row(Mark, varOne) for strFile, varOne in varRaw["marks"].items()}
            objKnown.lstChanges = [from_row(Change, varOne) for varOne in varRaw["changes"]]
        except (TypeError, KeyError, AttributeError):
            return Known()
        return objKnown

    def save(self, objKnown: Known) -> None:
        """Writes the list."""
        dicRow = to_row(objKnown)
        dicRow["marks"] = {strFile: to_row(objMark) for strFile, objMark in objKnown.dicMarks.items()}
        dicRow["changes"] = [to_row(objChange) for objChange in objKnown.lstChanges]
        write_json(self._pthRecords, dicRow)

    def look(self, pthRoot: Path, strBuild: str, dicFrom: Mapping[str, str], *, blnThorough: bool) -> list[Change]:
        """Compares every program file with last time, and returns what nobody can explain.

        A file may change when what brought it has another version now. Everything else is told, once for each change.
        Without blnThorough only files with another size or time are read, which takes no time at all.
        """
        with self._lckRecords:
            objOld = self.known()
            blnFirst = objOld.strServer != str(pthRoot)
            objNew = Known(str(pthRoot), strBuild) if blnFirst else objOld
            dicBefore = {} if blnFirst else objOld.dicMarks
            blnUpdated = not blnFirst and objOld.strBuild != strBuild
            # Kinds of files this record has never seen are learned.
            tupLearn = _SINCE_TWO if objNew.intKinds < _KINDS else ()
            objNew.strBuild, objNew.dicMarks, objNew.intKinds = strBuild, {}, _KINDS
            lstFound: list[Change] = []
            for pthFile in files(pthRoot, self._tupEndings, self._setSkipped):
                strFile = pthFile.relative_to(pthRoot).as_posix()
                objBefore = dicBefore.get(strFile)
                try:
                    objMark = self._mark(pthFile, objBefore, dicFrom.get(strFile, ""), blnThorough=blnThorough)
                except OSError:
                    # Somebody holds it open. It is looked at next time.
                    if objBefore is not None:
                        objNew.dicMarks[strFile] = objBefore
                    continue
                objNew.dicMarks[strFile] = objMark
                blnExplained = blnFirst or (
                    blnUpdated if not objMark.strFrom else objBefore is None or objBefore.strFrom != objMark.strFrom
                )
                blnExplained = blnExplained or (objBefore is None and strFile.lower().endswith(tupLearn))
                if not blnExplained and (objBefore is None or objBefore.strPrint != objMark.strPrint):
                    lstFound.append(Change(strFile, NEW if objBefore is None else CHANGED, objMark.strPrint))
            for strFile, objBefore in dicBefore.items():
                # What came with an add-on or a mod leaves with it.
                if strFile not in objNew.dicMarks and not objBefore.strFrom and not blnUpdated:
                    lstFound.append(Change(strFile, GONE))
            setAgain = {objChange.strFile for objChange in lstFound}
            objNew.lstChanges = [
                objChange for objChange in objNew.lstChanges if objChange.strFile not in setAgain
            ] + lstFound
            self.save(objNew)
            return lstFound

    @staticmethod
    def _mark(pthFile: Path, objBefore: Mark | None, strFrom: str, *, blnThorough: bool) -> Mark:
        """What a file looks like now. The content is only read when that is needed."""
        objDetails = pthFile.stat()
        blnSame = objBefore is not None and (objBefore.intSize, objBefore.intTime) == (
            objDetails.st_size,
            objDetails.st_mtime_ns,
        )
        blnRead = objBefore is None or not blnSame or blnThorough
        strPrint = print_of(pthFile, objDetails.st_size) if blnRead else objBefore.strPrint  # type: ignore[union-attr]
        return Mark(strPrint, objDetails.st_size, objDetails.st_mtime_ns, strFrom)

    def new_mods(self, lstNames: list[str]) -> list[str]:
        """The mods that were not there last time. The first look only learns."""
        with self._lckRecords:
            objKnown = self.known()
            lstNew = [strName for strName in lstNames if strName not in objKnown.lstMods] if objKnown.blnLooked else []
            if objKnown.lstMods != lstNames or not objKnown.blnLooked:
                objKnown.lstMods, objKnown.blnLooked = lstNames, True
                self.save(objKnown)
            return lstNew

    def settle(self, *strFiles: str) -> None:
        """The user says that these changes are fine. Without names, all of them are."""
        with self._lckRecords:
            objKnown = self.known()
            objKnown.lstChanges = [
                objChange for objChange in objKnown.lstChanges if strFiles and objChange.strFile not in strFiles
            ]
            self.save(objKnown)

    def allow_start(self, strName: str) -> None:
        """The user says that the server may start this program."""
        with self._lckRecords:
            objKnown = self.known()
            if strName not in objKnown.lstStarted:
                objKnown.lstStarted.append(strName)
                self.save(objKnown)
