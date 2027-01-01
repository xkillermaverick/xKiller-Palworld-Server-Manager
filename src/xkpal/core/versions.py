"""Remembers which versions of the server were here, and keeps older ones to go back to.

Steam hands out only the newest server without a login. So the one that is about to be replaced is kept in the server's
own folder, in ``kept-versions``, without worlds, settings, add-ons and mods. Going back swaps the two: the files only
change their places on the same disk, which takes a moment, and one that was swapped halfway is put back as it was.
"""

from __future__ import annotations

import contextlib
import os
import re
import shutil
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from . import versionlist
from .files import from_row, move_file, read_json, to_row, write_atomic, write_json
from .layout import SERVER_APP, ServerLayout
from .power import clone_file
from .tasks import Task

FOLDER = "kept-versions"
RECORD = Path("steamapps", f"appmanifest_{SERVER_APP}.acf")
# What stays free on the disk after a copy, for worlds and backups.
_SPARE = 10 * 1024**3
_STEP = 8 * 1024**2
_PLAN, _AWAY = "swap.json", ".leaving"
_TESTED = ".tested"  # A newer version that passed its test and waits for the update.
# Files beside the server that are the game's own. Everything else there is somebody's.
_TOP = ("palserver", "manifest_", "defaultpalworldsettings.ini", "steam_appid.txt")
# Libraries of the game among its programs. Loaders of mods sit in the same folder and must stay.
_LIBRARIES = (
    "palserver-",
    "boost_",
    "crashpad",
    "d3d12",
    "lib",
    "openimagedenoise",
    "steam",
    "tbb",
    "tier0_",
    "vstdlib_",
)
# Steam's own libraries, which it puts beside every server. They belong to no version of the game.
_STEAM = ("libsteam", "steamclient", "tier0_s", "vstdlib_s")
_LISTS = ("Manifest_NonUFSFiles_*.txt", "Manifest_DebugFiles_*.txt")


class VersionError(RuntimeError):
    """A version could not be kept or used, in words the user can read."""


@dataclass(slots=True)
class Version:
    """One version of the server that was in use here."""

    # Steam's two numbers for it. A version that was fetched by its manifest has no build.
    strBuild: str = ""
    strManifest: str = ""
    # What the server calls itself, known once it ran.
    strName: str = ""
    dblFirst: float = 0.0
    dblLast: float = 0.0

    @property
    def called(self) -> str:
        """What the server calls itself, as far as that is known."""
        return self.strName or versionlist.name_of(self.strManifest)

    @property
    def title(self) -> str:
        """The name to show."""
        strName = self.called
        if not strName:
            if self.strBuild:
                return f"Build {self.strBuild}"
            return f"Manifest {self.strManifest}" if self.strManifest else "Unknown version"
        return f"Version {strName}" if strName[0].isdigit() else f"The one {strName}"


@dataclass(frozen=True, slots=True)
class Kept:
    """An older version on this disk."""

    pthFolder: Path
    objVersion: Version
    intSize: int


@dataclass(slots=True)
class Turn:
    """The moment a world was played with a version for the first time after another one."""

    strWorldId: str = ""
    strName: str = ""
    dblAt: float = 0.0


class VersionLog:
    """The versions that were in use, and when each world was played with which."""

    # Seconds between two times the file is written because a version is still in use.
    KEEP_EVERY = 1800.0
    # More changes than anybody makes in years.
    MOST_TURNS = 300

    def __init__(self, pthLocation: Path) -> None:
        """Reads what is known. A file that cannot be read counts as nothing."""
        self._pthLocation = pthLocation
        self._lckRows = threading.RLock()
        self._lstRows: list[Version] = []
        self._lstTurns: list[Turn] = []
        self._dblKept = 0.0
        varStored = read_json(pthLocation)
        if isinstance(varStored, dict):
            with contextlib.suppress(TypeError):
                self._lstRows = [from_row(Version, varRow) for varRow in varStored.get("versions") or ()]
                self._lstTurns = [from_row(Turn, varRow) for varRow in varStored.get("turns") or ()]

    def note(self, objLayout: ServerLayout, strName: str, strWorldId: str = "", dblAt: float | None = None) -> None:
        """The server runs and says which version it is."""
        dblAt = time.time() if dblAt is None else dblAt
        objSeen = identify(objLayout)
        strName = strName.strip().removeprefix("v")
        if not (objSeen.strBuild or objSeen.strManifest):
            return
        with self._lckRows:
            objRow = self._row(objSeen)
            blnNew = objRow is None or objRow.strName != strName
            if objRow is None:
                objRow = objSeen
                objRow.dblFirst = dblAt
                self._lstRows.append(objRow)
            objRow.strName, objRow.dblLast = strName or objRow.strName, dblAt
            objRow.strManifest = objRow.strManifest or objSeen.strManifest
            if strWorldId and strName and self.played_with(strWorldId) != strName:
                blnNew = True
                self._lstTurns.append(Turn(strWorldId, strName, dblAt))
                del self._lstTurns[: -self.MOST_TURNS]
            if blnNew or not 0 <= dblAt - self._dblKept < self.KEEP_EVERY:
                self._dblKept = dblAt
                self.keep()

    def _row(self, objSeen: Version) -> Version | None:
        """What is remembered about a version."""
        for objRow in self._lstRows:
            if objSeen.strBuild and objRow.strBuild == objSeen.strBuild:
                return objRow
            if objSeen.strManifest and objRow.strManifest == objSeen.strManifest:
                return objRow
        return None

    def know(self, objSeen: Version) -> Version:
        """Adds what is remembered to what Steam's record says."""
        with self._lckRows:
            return self._row(objSeen) or objSeen

    def rows(self) -> list[Version]:
        """Every version that was in use, the last one first."""
        with self._lckRows:
            return sorted(self._lstRows, key=lambda objRow: objRow.dblLast, reverse=True)

    def played_with(self, strWorldId: str) -> str:
        """The version a world was last played with, or nothing."""
        with self._lckRows:
            return next((objTurn.strName for objTurn in reversed(self._lstTurns) if objTurn.strWorldId == strWorldId), "")

    def played_until(self, strWorldId: str, strName: str) -> tuple[float, float] | None:
        """From when to when a world was played with a version the last time, when another one came after it."""
        with self._lckRows:
            dblNext = 0.0
            for objTurn in reversed(self._lstTurns):
                if objTurn.strWorldId == strWorldId:
                    if objTurn.strName == strName:
                        return (objTurn.dblAt, dblNext) if dblNext else None
                    dblNext = objTurn.dblAt
        return None

    def keep(self) -> None:
        """Writes everything."""
        with self._lckRows, contextlib.suppress(OSError):
            lstRows, lstTurns = ([to_row(objOne) for objOne in lstAll] for lstAll in (self._lstRows, self._lstTurns))
            write_json(self._pthLocation, {"versions": lstRows, "turns": lstTurns})


# What is where


def identify(objLayout: ServerLayout) -> Version:
    """The two numbers in Steam's record. Both are empty when there is no record."""
    pthRecord = objLayout.manifest()
    if pthRecord is None:
        return Version()
    try:
        strText = pthRecord.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return Version()
    mchPart = re.search(rf'"{versionlist.depot(objLayout.blnWindows)}"\s*\{{[^{{}}]*?"manifest"\s+"(\d+)"', strText)
    return Version(objLayout.installed_build(), mchPart[1] if mchPart else "")


def write_record(objLayout: ServerLayout, strBuild: str = "", strManifest: str = "") -> None:
    """Writes down which build is installed, where SteamCMD would, for files that came another way."""
    dicFacts = {"appid": SERVER_APP, "name": "Palworld Dedicated Server", "StateFlags": 4, "installdir": "PalServer"}
    if strBuild:
        dicFacts["buildid"] = strBuild
    strFacts = "".join(f'\t"{strName}"\t\t"{varValue}"\n' for strName, varValue in dicFacts.items())
    if strManifest:
        intDepot = versionlist.depot(objLayout.blnWindows)
        strFacts += (
            f'\t"InstalledDepots"\n\t{{\n\t\t"{intDepot}"\n\t\t{{\n\t\t\t"manifest"\t\t"{strManifest}"\n\t\t}}\n\t}}\n'
        )
    write_atomic(objLayout.pthRoot / RECORD, f'"AppState"\n{{\n{strFacts}}}\n'.encode())


def folder(objLayout: ServerLayout) -> Path:
    """Where older versions of this server are kept."""
    return objLayout.pthRoot / FOLDER


def kept(objLayout: ServerLayout, objLog: VersionLog) -> list[Kept]:
    """The older versions on this disk, the one that was used last first."""
    lstFound = []
    try:
        lstFolders = [pthOne for pthOne in folder(objLayout).iterdir() if pthOne.is_dir() and pthOne.name[0] != "."]
    except OSError:
        return []
    for pthOne in lstFolders:
        objInside = ServerLayout(pthOne, objLayout.blnWindows)
        if objInside.installed:
            lstFound.append(Kept(pthOne, objLog.know(identify(objInside)), _size(pthOne)))
    return sorted(lstFound, key=lambda objKept: objKept.objVersion.dblLast, reverse=True)


def _size(pthFolder: Path) -> int:
    """How much room a folder takes."""
    return sum(pthFile.stat().st_size for pthFile in pthFolder.rglob("*") if pthFile.is_file())


def game_files(objLayout: ServerLayout) -> Iterator[Path]:
    """The files that came with the game, seen from the server's folder. Nothing of the user, and no add-on or mod."""
    pthRoot, pthBinaries = objLayout.pthRoot, objLayout.binaries
    setListed = _listed(pthRoot)
    for pthFile in sorted(pthRoot.iterdir()):
        if pthFile.is_file() and pthFile.name.lower().startswith(_TOP):
            yield pthFile.relative_to(pthRoot)
    for strPart in ("Engine", "Pal/Plugins", "Pal/Content", "Pal/Binaries"):
        for strFolder, lstFolders, lstFiles in os.walk(pthRoot / strPart):
            pthFolder = Path(strFolder)
            lstFolders[:] = sorted(
                strName
                for strName in lstFolders
                if strName.lower() != "saved" and not (pthFolder / strName).is_symlink() and pthFolder != objLayout.paks
            )
            for strName in sorted(lstFiles):
                pthFile = (pthFolder / strName).relative_to(pthRoot)
                strLower = strName.lower()
                if pthFolder == objLayout.paks and not strLower.startswith(("pal-", "global.")):
                    continue
                if pthFolder.is_relative_to(pthBinaries):
                    strFirst = (pthFolder / strName).relative_to(pthBinaries).parts[0].lower()
                    if pthFile.as_posix().lower() not in setListed and not strFirst.startswith(_LIBRARIES):
                        continue
                yield pthFile


def _listed(pthRoot: Path) -> set[str]:
    """The files the game names in its own lists, in small letters."""
    setListed = set()
    for strPattern in _LISTS:
        for pthList in pthRoot.glob(strPattern):
            with contextlib.suppress(OSError):
                for strLine in pthList.read_text(encoding="utf-8", errors="replace").splitlines():
                    setListed.add(strLine.partition("\t")[0].strip().replace("\\", "/").lower())
    return setListed


# Keeping a copy


def keep(objLayout: ServerLayout, objTask: Task, objOwner: ServerLayout | None = None) -> Path | None:
    """Copies the installed version aside, for ``objOwner`` when that is another server. None when it is already there.

    Raises VersionError when there is not enough room, or when the copy did not work out.
    """
    objVersion = identify(objLayout)
    if not (objVersion.strBuild or objVersion.strManifest):
        raise VersionError("Steam's record of the installed version is missing, so it was not kept.")
    pthTarget = _place(objOwner or objLayout, objVersion)
    if ServerLayout(pthTarget, objLayout.blnWindows).installed:
        return None
    pthPartial = pthTarget.with_name(f".{pthTarget.name}")
    lstFiles = list(game_files(objLayout))
    intTotal = sum((objLayout.pthRoot / pthFile).stat().st_size for pthFile in lstFiles)
    strDoing = "Keeping the old version" if objOwner is None else "Copying from another server here"
    try:
        shutil.rmtree(pthPartial, ignore_errors=True)
        pthPartial.mkdir(parents=True)
        if shutil.disk_usage(pthPartial).free < intTotal + _SPARE:
            raise VersionError("There is not enough free space to keep the old version, so you cannot go back to it.")
        intDone = 0
        for pthFile in lstFiles:
            pthTo = pthPartial / pthFile
            pthTo.parent.mkdir(parents=True, exist_ok=True)
            intDone = _copy(objLayout.pthRoot / pthFile, pthTo, objTask, intDone, intTotal, strDoing)
        pthRecord = objLayout.manifest()
        assert pthRecord is not None
        (pthPartial / RECORD).parent.mkdir(exist_ok=True)
        shutil.copy2(pthRecord, pthPartial / RECORD)
        shutil.rmtree(pthTarget, ignore_errors=True)
        pthPartial.rename(pthTarget)
    except OSError as excError:
        raise VersionError(f"The old version could not be kept: {excError.strerror or excError}") from excError
    finally:
        shutil.rmtree(pthPartial, ignore_errors=True)
    return pthTarget


def _place(objLayout: ServerLayout, objVersion: Version) -> Path:
    """The folder for one version."""
    return folder(objLayout) / (objVersion.strBuild or f"m{objVersion.strManifest}")


def _copy(pthFrom: Path, pthTo: Path, objTask: Task, intDone: int, intTotal: int, strDoing: str) -> int:
    """Copies one file and says how far everything is. Nearly all of it is one large file, so it goes in pieces."""
    if clone_file(pthFrom, pthTo):
        return intDone + pthTo.stat().st_size
    with pthFrom.open("rb") as filFrom, pthTo.open("wb") as filTo:
        while bytPiece := filFrom.read(_STEP):
            objTask.check()
            filTo.write(bytPiece)
            intDone += len(bytPiece)
            objTask.update(strDoing, intDone * 100 / max(1, intTotal))
    shutil.copystat(pthFrom, pthTo)
    return intDone


def _steam_files(objLayout: ServerLayout) -> list[Path]:
    """What Steam put beside the server for itself. Without it, Steam would send that part again."""
    return [
        pthFile.relative_to(objLayout.pthRoot)
        for pthFolder in (objLayout.pthRoot, objLayout.pthRoot / "linux64")
        for pthFile in pthFolder.glob("*")
        if pthFile.is_file() and pthFile.name.lower().startswith(_STEAM)
    ]


def whole(objLayout: ServerLayout) -> bool:
    """Says if Steam had finished with this server, so that nothing of it is half done."""
    pthRecord = objLayout.manifest()
    if pthRecord is None or not objLayout.installed:
        return False
    try:
        return bool(re.search(r'"StateFlags"\s+"4"', pthRecord.read_text(encoding="utf-8", errors="replace")))
    except OSError:
        return False


def bring(objFrom: ServerLayout, objTo: ServerLayout, objTask: Task) -> None:
    """Gives a server the version that another one on this computer has.

    Everything is copied beside it first and then put in place at once. The version that was there is kept, like before
    every change. Raises VersionError when it did not work out, and then the server is as it was.
    """
    objVersion = identify(objFrom)
    keep(objFrom, objTask, objTo)
    pthReady = _place(objTo, objVersion)
    for pthFile in _steam_files(objFrom):
        if not (pthReady / pthFile).exists():
            (pthReady / pthFile).parent.mkdir(exist_ok=True)
            shutil.copy2(objFrom.pthRoot / pthFile, pthReady / pthFile)
    if identify(objFrom) != objVersion or not whole(objFrom):
        shutil.rmtree(pthReady, ignore_errors=True)
        raise VersionError("The other server was changed at the same time.")
    if objTo.installed:
        swap(objTo, Kept(pthReady, objVersion, 0))
        return
    try:
        for pthFile in [pthOne for pthOne in pthReady.rglob("*") if pthOne.is_file()]:
            move_file(pthFile, objTo.pthRoot / pthFile.relative_to(pthReady))
    except OSError as excError:
        raise VersionError(f"The files could not be put in place: {excError.strerror or excError}") from excError
    finally:
        shutil.rmtree(pthReady, ignore_errors=True)


def set_aside(objCopy: ServerLayout, objOwner: ServerLayout) -> None:
    """Keeps the version in the copy of a server that is about to be deleted. Its files are moved, so this takes no time."""
    pthReady = folder(objOwner) / _TESTED
    pthRecord = objCopy.manifest()
    shutil.rmtree(pthReady, ignore_errors=True)
    if pthRecord is None or not whole(objCopy):
        return
    try:
        for pthFile in {*game_files(objCopy), *_steam_files(objCopy)}:
            move_file(objCopy.pthRoot / pthFile, pthReady / pthFile)
        move_file(pthRecord, pthReady / RECORD)
    except OSError:
        shutil.rmtree(pthReady, ignore_errors=True)


def tested(objLayout: ServerLayout) -> Kept | None:
    """The version that passed its test and waits for the update."""
    pthReady = folder(objLayout) / _TESTED
    objReady = ServerLayout(pthReady, objLayout.blnWindows)
    return Kept(pthReady, identify(objReady), 0) if (pthReady / RECORD).is_file() and objReady.installed else None


def forget_tested(objLayout: ServerLayout) -> None:
    """Deletes it, because there is a newer one."""
    shutil.rmtree(folder(objLayout) / _TESTED, ignore_errors=True)


def thin(objLayout: ServerLayout, objLog: VersionLog, intKeep: int) -> None:
    """Removes all but the newest few. One that was fetched from Steam on purpose stays."""
    lstOwn = [objKept for objKept in kept(objLayout, objLog) if objKept.objVersion.strBuild]
    for objKept in lstOwn[max(0, intKeep) :]:
        shutil.rmtree(objKept.pthFolder, ignore_errors=True)


# Going back


def swap(objLayout: ServerLayout, objKept: Kept) -> None:
    """Puts an older version in place, and keeps the one that was there.

    The plan is written first. When something fails, or the power goes, put_right makes it undone.
    """
    pthAll, pthRoot, pthOlder = folder(objLayout), objLayout.pthRoot, objKept.pthFolder
    put_right(objLayout)
    objLeaving = identify(objLayout)
    if not (pthRoot / RECORD).is_file() or not (objLeaving.strBuild or objLeaving.strManifest):
        raise VersionError("Steam looks after this server's version. Use Repair on Server setup once, then this app does.")
    pthAway = pthAll / _AWAY
    lstComing = [pthFile.relative_to(pthOlder) for pthFile in sorted(pthOlder.rglob("*")) if pthFile.is_file()]
    # What would be overwritten leaves too, even when it was not known as a file of the game.
    dicLeaving = dict.fromkeys([*game_files(objLayout), RECORD, *lstComing])
    try:
        write_json(pthAll / _PLAN, {"from": pthOlder.name, "coming": [pthFile.as_posix() for pthFile in lstComing]})
        for pthFile in dicLeaving:
            if (pthRoot / pthFile).exists():
                move_file(pthRoot / pthFile, pthAway / pthFile)
        for pthFile in lstComing:
            move_file(pthOlder / pthFile, pthRoot / pthFile)
        if not objLayout.installed:
            raise VersionError("The kept version is not complete, so the server stayed as it was.")
    except (OSError, VersionError) as excError:
        put_right(objLayout)
        if isinstance(excError, VersionError):
            raise
        raise VersionError(
            f"The server stayed as it was, because a file could not be moved: {excError.strerror or excError}"
        ) from excError
    (pthAll / _PLAN).unlink()
    shutil.rmtree(pthOlder, ignore_errors=True)
    pthPlace = _place(objLayout, objLeaving)
    shutil.rmtree(pthPlace, ignore_errors=True)
    pthAway.rename(pthPlace)


def put_right(objLayout: ServerLayout) -> bool:
    """Undoes a swap that was not finished. Says if there was one."""
    pthAll, pthRoot = folder(objLayout), objLayout.pthRoot
    pthAway = pthAll / _AWAY
    varPlan = read_json(pthAll / _PLAN)
    if not isinstance(varPlan, dict):
        if not pthAway.is_dir():
            return False
        # The swap was finished, only the last name was missing.
        objAway = ServerLayout(pthAway, objLayout.blnWindows)
        pthPlace = _place(objLayout, identify(objAway))
        if objAway.installed and not pthPlace.exists():
            pthAway.rename(pthPlace)
        else:
            shutil.rmtree(pthAway, ignore_errors=True)
        return False
    pthOlder = pthAll / Path(str(varPlan.get("from"))).name
    for strFile in varPlan.get("coming") or ():
        pthHere, pthThere = pthRoot / strFile, pthOlder / strFile
        if pthHere.exists() and not pthThere.exists() and pthHere.resolve().is_relative_to(pthRoot.resolve()):
            move_file(pthHere, pthThere)
    if pthAway.is_dir():
        for pthFile in [pthOne for pthOne in pthAway.rglob("*") if pthOne.is_file()]:
            move_file(pthFile, pthRoot / pthFile.relative_to(pthAway))
        shutil.rmtree(pthAway, ignore_errors=True)
    (pthAll / _PLAN).unlink()
    return True


def take_in(objLayout: ServerLayout, pthFrom: Path, strManifest: str) -> Path:
    """Takes what Steam downloaded into the folder with the older versions."""
    pthTarget = _place(objLayout, Version("", strManifest))
    objInside = ServerLayout(pthTarget, objLayout.blnWindows)
    try:
        shutil.rmtree(pthTarget, ignore_errors=True)
        for pthFile in [pthOne for pthOne in pthFrom.rglob("*") if pthOne.is_file()]:
            move_file(pthFile, pthTarget / pthFile.relative_to(pthFrom))
        # A list of files from Steam does not say which of them are programs.
        for pthProgram in () if objLayout.blnWindows else (objInside.launcher, objInside.console_binary):
            pthProgram.chmod(pthProgram.stat().st_mode | 0o755)
        write_record(objInside, strManifest=strManifest)
    except OSError as excError:
        shutil.rmtree(pthTarget, ignore_errors=True)
        raise VersionError(f"The version could not be put in its place: {excError.strerror or excError}") from excError
    shutil.rmtree(pthFrom, ignore_errors=True)
    if not objInside.installed:
        shutil.rmtree(pthTarget, ignore_errors=True)
        raise VersionError("What Steam sent is not a complete server.")
    return pthTarget


def newer(strOne: str, strOther: str) -> bool:
    """Says if one version is newer than another. False when one of them has no number."""
    lstOne, lstOther = ([int(strPart) for strPart in re.findall(r"\d+", strName)] for strName in (strOne, strOther))
    if not (strOne[:1].isdigit() and strOther[:1].isdigit()):
        return False
    # The last number counts the days of work on it and is not always known, so only shared places are compared.
    intShared = min(len(lstOne), len(lstOther))
    return lstOne[:intShared] > lstOther[:intShared]
