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
from ..files import open_zip, read_json, remove_tree, write_json
from ..layout import WINDOWS
from ..programs import ProgramError, run_long
from ..tasks import Task
from .backends import ALL
from .makers import Gone, Program, Release, latest, order

_LARGEST = 1024**3
_SLOW = 60.0  # Seconds a program has to say its version. A virus scanner reads it first.
# The control panel and the websites each have a kit, but there is one list. Only held while it is written.
_LCK_LIST = threading.Lock()


class KitError(RuntimeError):
    """A program could not be installed, in words the user can read."""


class Kit:
    """The programs that are here. Each version has a folder of its own, so a new one never touches the one in use."""

    def __init__(self, pthFolder: Path) -> None:
        """``pthFolder`` holds the programs and the list of them."""
        self.pthFolder = pthFolder
        self._pthList = pthFolder / "programs.json"
        self._lckWork = threading.Lock()
        # The newest versions that are known, by program, and the chosen ones that their makers took away.
        self.dicNewest: dict[str, Release] = {}
        self.dicGone: dict[str, str] = {}

    def _row(self, objProgram: Program) -> dict[str, str]:
        """What the list says about a program: its version, the one before, and the one that did not work."""
        varRaw = read_json(self._pthList)
        varRow = varRaw.get(objProgram.strId) if isinstance(varRaw, dict) else None
        return {str(strKey): str(varOne) for strKey, varOne in varRow.items()} if isinstance(varRow, dict) else {}

    def _keep(self, objProgram: Program, dicRow: dict[str, str]) -> None:
        """Writes down what is here now."""
        with _LCK_LIST:
            varRaw = read_json(self._pthList)
            write_json(self._pthList, {**(varRaw if isinstance(varRaw, dict) else {}), objProgram.strId: dicRow})

    def _file(self, objProgram: Program, strFolder: str) -> Path:
        """Where the file to start of one version is."""
        if objProgram.blnInPlace:
            return objProgram.in_system() or Path("/nowhere")
        return self.pthFolder / objProgram.strId / strFolder / objProgram.strFile

    def _folder(self, objProgram: Program) -> str:
        """The folder of the version in use, or nothing."""
        strFolder = self._row(objProgram).get("version", "")
        return strFolder if strFolder and self._file(objProgram, strFolder).is_file() else ""

    def version(self, objProgram: Program) -> str:
        """The version in use, or nothing."""
        return self._folder(objProgram).partition("-")[0]

    def line(self, objProgram: Program) -> str:
        """The line somebody chose to stay on. Empty means always the newest."""
        return self._row(objProgram).get("line", "")

    def stay(self, objProgram: Program, strLine: str) -> None:
        """Keeps a program that is here on one line from now on."""
        self._keep(objProgram, {**self._row(objProgram), "line": strLine})

    def file(self, objProgram: Program) -> Path:
        """The file to start."""
        if not (strFolder := self._folder(objProgram)):
            raise KitError(f"{objProgram.strName} is not installed.")
        return self._file(objProgram, strFolder)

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
                try:
                    self.dicNewest[objProgram.strId] = latest(objProgram, self.line(objProgram))
                    self.dicGone.pop(objProgram.strId, None)
                except Gone as excError:
                    self.dicGone[objProgram.strId] = str(excError)

    def newer(self, objProgram: Program) -> str:
        """A newer version than the one in use, unless it already failed here."""
        objNewest, strHave = self.dicNewest.get(objProgram.strId), self._folder(objProgram)
        if objNewest is None or not strHave or objNewest.folder in (strHave, self._row(objProgram).get("failed")):
            return ""
        # The same number with another build counts too: a store closes holes that way.
        return objNewest.strVersion if order(objNewest.strVersion) >= order(self.version(objProgram)) else ""

    # Installing

    def install(self, objProgram: Program, objTask: Task, strLine: str | None = None) -> str:
        """Gets the newest version, tries it, and uses it from now on. Returns its number.

        ``strLine`` stays on one line, such as 1.30. Without it, what was chosen before still counts.
        """
        with self._lckWork:
            objTask.update(f"Looking for {objProgram.strName}")
            blnSystem = objProgram.objPackage is not None and not WINDOWS
            if blnSystem and objProgram.in_system() is None:
                if strRival := objProgram.rival():
                    raise KitError(f"{strRival} is on this computer, and {objProgram.strName} would replace it.")
                try:
                    objProgram.objPackage.install(objTask)
                except ProgramError as excError:
                    raise KitError(str(excError)) from excError
            strLine = self.line(objProgram) if strLine is None else strLine
            objRelease = latest(objProgram, strLine)
            self.dicNewest[objProgram.strId] = objRelease
            strHave = self._folder(objProgram)
            if strHave == objRelease.folder:
                self._keep(objProgram, {**self._row(objProgram), "line": strLine})
                return objRelease.strVersion
            pthTarget = self.pthFolder / objProgram.strId / objRelease.folder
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
                if objProgram.blnInPlace:
                    pthTarget.mkdir(parents=True)
                elif blnSystem:
                    # A copy, so that the right to use the ports 80 and 443 is only for this one.
                    pthTarget.mkdir(parents=True)
                    shutil.copy(objProgram.in_system(), pthTarget / objProgram.strFile)
                else:
                    _lay_out(pthPacked, objRelease.strUrl, pthTarget, objProgram)
                self._try(objProgram, objRelease, objTask)
            except BaseException:
                with contextlib.suppress(OSError):
                    remove_tree(pthTarget)
                raise
            finally:
                pthPacked.unlink(missing_ok=True)
            self._keep(objProgram, {"version": objRelease.folder, "before": strHave, "line": strLine})
            self._tidy(objProgram)
            return objRelease.strVersion

    def _try(self, objProgram: Program, objRelease: Release, objTask: Task) -> None:
        """Lets the new version say its number. That proves that it starts here."""
        strVersion = objRelease.strVersion
        try:
            _intCode, strSaid = run_long(
                [str(self._file(objProgram, objRelease.folder)), *objProgram.tupAsk], objTask, dblLimit=_SLOW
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
            if objProgram.blnInPlace or not strBefore or not self._file(objProgram, strBefore).is_file():
                return ""
            strFailed, strLine = dicRow.get("version", ""), dicRow.get("line", "")
            # Somebody who went to another line and has to go back is on the old one again.
            if strLine and not f"{strBefore.partition('-')[0]}.".startswith(f"{strLine}."):
                strLine = ""
            self._keep(objProgram, {"version": strBefore, "failed": strFailed, "line": strLine})
            return strBefore.partition("-")[0]

    def settle(self, objProgram: Program) -> None:
        """The version in use has proved itself, so the one before is not needed any more."""
        with self._lckWork:
            dicRow = self._row(objProgram)
            if dicRow.get("before"):
                self._keep(objProgram, {"version": dicRow["version"], "line": dicRow.get("line", "")})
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
        """Ends copies that are still running because the app was cut off. They would be in the way.

        One that this app started itself is no leftover: two parts of the app can use the same program.
        """
        pthOurs = self.pthFolder / objProgram.strId
        setStarted = {prcOne.pid for prcOne in psutil.Process().children(recursive=True)}
        for prcOne in psutil.process_iter(["exe"]):
            with contextlib.suppress(psutil.Error, OSError, ValueError):
                if prcOne.info["exe"] and prcOne.pid not in setStarted and Path(prcOne.info["exe"]).is_relative_to(pthOurs):
                    prcOne.kill()
                    prcOne.wait(5)


def _lay_out(pthPacked: Path, strUrl: str, pthTarget: Path, objProgram: Program) -> None:
    """Puts the files of a download where they belong. Some makers pack one folder around everything, which goes."""
    pthTarget.mkdir(parents=True)
    strKind = strUrl.lower().rpartition("/")[2]
    try:
        if strKind.endswith(".zip"):
            with open_zip(pthPacked) as filZip:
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
