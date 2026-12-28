"""Installs these programs in the app's own folder, tries every version before it is used, and can go back."""

from __future__ import annotations

import contextlib
import shutil
import tarfile
import threading
import time
import zipfile
from pathlib import Path

import psutil

from ..download import DownloadError, download
from ..files import read_json, remove_tree, write_json
from ..layout import WINDOWS
from ..programs import ProgramError, run_long
from ..tasks import Task
from .makers import ALL, Program, latest, order

_LARGEST = 1024**3
_SLOW = 60.0  # Seconds a program has to say its version. A virus scanner reads it first.


class KitError(RuntimeError):
    """A program could not be installed, in words the user can read."""


class Kit:
    """The programs that are here. Each version has a folder of its own, so a new one never touches the one in use."""

    def __init__(self, pthFolder: Path) -> None:
        """``pthFolder`` holds the programs and the list of them."""
        self.pthFolder = pthFolder
        self._pthList = pthFolder / "programs.json"
        self._lckWork = threading.Lock()
        # The newest versions that are known, by program.
        self.dicNewest: dict[str, str] = {}

    def _row(self, objProgram: Program) -> dict[str, str]:
        """What the list says about a program: its version, the one before, and the one that did not work."""
        varRaw = read_json(self._pthList)
        varRow = varRaw.get(objProgram.strId) if isinstance(varRaw, dict) else None
        return {str(strKey): str(varOne) for strKey, varOne in varRow.items()} if isinstance(varRow, dict) else {}

    def _keep(self, objProgram: Program, dicRow: dict[str, str]) -> None:
        """Writes down what is here now."""
        varRaw = read_json(self._pthList)
        write_json(self._pthList, {**(varRaw if isinstance(varRaw, dict) else {}), objProgram.strId: dicRow})

    def _file(self, objProgram: Program, strVersion: str) -> Path:
        """Where the file to start of one version is."""
        return self.pthFolder / objProgram.strId / strVersion / objProgram.strFile

    def version(self, objProgram: Program) -> str:
        """The version in use, or nothing."""
        strVersion = self._row(objProgram).get("version", "")
        return strVersion if strVersion and self._file(objProgram, strVersion).is_file() else ""

    def file(self, objProgram: Program) -> Path:
        """The file to start."""
        if not (strVersion := self.version(objProgram)):
            raise KitError(f"{objProgram.strName} is not installed.")
        return self._file(objProgram, strVersion)

    def data(self, objProgram: Program) -> Path:
        """Where a program keeps what is its own. It stays when the version changes, and only this user can read it."""
        pthData = self.pthFolder / objProgram.strId / "data"
        pthData.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError):
            pthData.chmod(0o700)
        return pthData

    # What is new

    def look(self) -> None:
        """Asks the makers for the newest version of everything that is installed."""
        for objProgram in ALL:
            if self.version(objProgram):
                self.dicNewest[objProgram.strId] = latest(objProgram).strVersion

    def newer(self, objProgram: Program) -> str:
        """A newer version than the one in use, unless it already failed here."""
        strNewest, strHave = self.dicNewest.get(objProgram.strId, ""), self.version(objProgram)
        blnNew = bool(strHave) and order(strNewest) > order(strHave)
        return strNewest if blnNew and strNewest != self._row(objProgram).get("failed") else ""

    # Installing

    def install(self, objProgram: Program, objTask: Task) -> str:
        """Gets the newest version, tries it, and uses it from now on. Returns its number."""
        with self._lckWork:
            objTask.update(f"Looking for {objProgram.strName}")
            blnSystem = objProgram.objPackage is not None and not WINDOWS
            if blnSystem and objProgram.in_system() is None:
                try:
                    objProgram.objPackage.install(objTask)
                except ProgramError as excError:
                    raise KitError(str(excError)) from excError
            objRelease = latest(objProgram)
            self.dicNewest[objProgram.strId] = objRelease.strVersion
            strHave = self.version(objProgram)
            if strHave == objRelease.strVersion:
                return strHave
            pthTarget = self._file(objProgram, objRelease.strVersion).parent
            pthPacked = self.pthFolder / objProgram.strId / f"{objRelease.strVersion}.part"
            try:
                if not blnSystem:
                    download(
                        objRelease.strUrl,
                        pthPacked,
                        objTask,
                        strSha256=objRelease.strSha256,
                        intSize=objRelease.intSize,
                        intLimit=_LARGEST,
                        dicHeaders=objRelease.dicHeaders,
                        strName=objProgram.strName,
                    )
                objTask.update(f"Trying {objProgram.strName}")
                remove_tree(pthTarget)
                if blnSystem:
                    # A copy, so that the right to use the ports 80 and 443 is only for this one.
                    pthTarget.mkdir(parents=True)
                    shutil.copy(objProgram.in_system(), pthTarget / objProgram.strFile)
                else:
                    _lay_out(pthPacked, objRelease.strUrl, pthTarget, objProgram)
                self._try(objProgram, objRelease.strVersion, objTask)
            except BaseException:
                with contextlib.suppress(OSError):
                    remove_tree(pthTarget)
                raise
            finally:
                pthPacked.unlink(missing_ok=True)
            self._keep(objProgram, {"version": objRelease.strVersion, "before": strHave})
            self._tidy(objProgram)
            return objRelease.strVersion

    def _try(self, objProgram: Program, strVersion: str, objTask: Task) -> None:
        """Lets the new version say its number. That proves that it starts here."""
        try:
            _intCode, strSaid = run_long(
                [str(self._file(objProgram, strVersion)), *objProgram.tupAsk], objTask, dblLimit=_SLOW
            )
        except ProgramError as excError:
            raise KitError(f"{objProgram.strName} {strVersion} does not start here. {excError}") from excError
        if strVersion not in strSaid:
            raise KitError(f"{objProgram.strName} {strVersion} does not start here.")

    def back(self, objProgram: Program) -> str:
        """Goes back to the version before, because the new one does not work. Returns its number, or nothing."""
        with self._lckWork:
            dicRow = self._row(objProgram)
            strBefore = dicRow.get("before", "")
            if not strBefore or not self._file(objProgram, strBefore).is_file():
                return ""
            self._keep(objProgram, {"version": strBefore, "failed": dicRow.get("version", "")})
            return strBefore

    def settle(self, objProgram: Program) -> None:
        """The version in use has proved itself, so the one before is not needed any more."""
        with self._lckWork:
            dicRow = self._row(objProgram)
            if dicRow.get("before"):
                self._keep(objProgram, {"version": dicRow["version"]})
                self._tidy(objProgram)

    def remove(self, objProgram: Program) -> None:
        """Takes a program out again, with everything that belongs to it."""
        with self._lckWork:
            self.end_leftovers(objProgram)
            remove_tree(self.pthFolder / objProgram.strId)
            self._keep(objProgram, {})

    def _tidy(self, objProgram: Program) -> None:
        """Deletes the versions nobody needs. One that is still in use goes the next time."""
        dicRow = self._row(objProgram)
        setKeep = {dicRow.get("version"), dicRow.get("before"), "data"}
        for pthOne in (self.pthFolder / objProgram.strId).iterdir():
            if pthOne.is_dir() and pthOne.name not in setKeep:
                with contextlib.suppress(OSError):
                    remove_tree(pthOne)

    def end_leftovers(self, objProgram: Program) -> None:
        """Ends copies that are still running because the app was cut off. They would be in the way."""
        pthOurs = self.pthFolder / objProgram.strId
        for prcOne in psutil.process_iter(["exe"]):
            with contextlib.suppress(psutil.Error, OSError, ValueError):
                if prcOne.info["exe"] and Path(prcOne.info["exe"]).is_relative_to(pthOurs):
                    prcOne.kill()
                    prcOne.wait(5)


def _lay_out(pthPacked: Path, strUrl: str, pthTarget: Path, objProgram: Program) -> None:
    """Puts the files of a download where they belong. Some makers pack one folder around everything, which goes."""
    pthTarget.mkdir(parents=True)
    strKind = strUrl.lower().rpartition("/")[2]
    try:
        if strKind.endswith(".zip"):
            with zipfile.ZipFile(pthPacked) as filZip:
                if sum(objItem.file_size for objItem in filZip.infolist()) > 4 * _LARGEST:
                    raise KitError(f"The download of {objProgram.strName} is too large.")
                # It never writes outside the folder, whatever the names in the file say.
                filZip.extractall(pthTarget)  # noqa: S202
        elif strKind.endswith((".tgz", ".tar.gz")):
            with tarfile.open(pthPacked) as filTar:
                filTar.extractall(pthTarget, filter="data")
        else:
            shutil.copyfile(pthPacked, pthTarget / objProgram.strFile)
    except (zipfile.BadZipFile, tarfile.TarError, EOFError) as excError:
        raise KitError(f"The download of {objProgram.strName} is damaged.") from excError
    lstInside = list(pthTarget.iterdir())
    if len(lstInside) == 1 and lstInside[0].is_dir():
        pthAround = lstInside[0].rename(pthTarget / f".{time.time_ns()}")
        for pthOne in list(pthAround.iterdir()):
            pthOne.rename(pthTarget / pthOne.name)
        pthAround.rmdir()
    pthMain = pthTarget / objProgram.strFile
    if not pthMain.is_file():
        raise DownloadError(f"The download of {objProgram.strName} has no {objProgram.strFile} in it.")
    if not WINDOWS:
        pthMain.chmod(0o755)
