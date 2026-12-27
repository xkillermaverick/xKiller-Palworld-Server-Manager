"""Keeps the fingerprints of the program files in the server's folder, and notices when one is not what it was."""

from __future__ import annotations

import contextlib
import os
import threading
import time
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path

import psutil

from ..files import fingerprint, from_row, read_json, to_row, write_json

ENDINGS = (".exe", ".dll", ".so", ".sh", ".bat", ".cmd")
# The server's own folder for worlds and settings, what Steam puts beside a download, and older versions that do not run.
_SKIPPED = frozenset({"saved", "steamapps", "__pycache__", "kept-versions"})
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


def files(pthRoot: Path) -> Iterator[Path]:
    """The program files of a server. Links are not followed, so nothing outside is read."""
    for strFolder, lstFolders, lstFiles in os.walk(pthRoot):
        lstFolders[:] = [strName for strName in lstFolders if strName.lower() not in _SKIPPED]
        for strName in lstFiles:
            pthFile = Path(strFolder, strName)
            if strName.lower().endswith(ENDINGS) and not pthFile.is_symlink():
                yield pthFile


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

    def __init__(self, pthRecords: Path) -> None:
        """Keeps the list in pthRecords."""
        self._pthRecords = pthRecords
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
            objNew.strBuild, objNew.dicMarks = strBuild, {}
            lstFound: list[Change] = []
            for pthFile in files(pthRoot):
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
        strPrint = objBefore.strPrint if objBefore is not None and blnSame and not blnThorough else fingerprint(pthFile)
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
