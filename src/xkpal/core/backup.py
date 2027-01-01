"""World backups: checked after writing, thinned with care, restored reversibly."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import shutil
import time
import zipfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path, PurePosixPath

from . import ownwork, saves
from .files import open_zip, replace_with_retry
from .layout import ServerLayout
from .settings import BackupSettings
from .tasks import Task

logApp = logging.getLogger(__name__)

MANIFEST = "backup.json"
# A copy that Palworld made, as it lies beside the world or kept as a backup of this app.
FROM_GAME = "game"
# What could still be read of a damaged backup.
MENDED = "mended"
_NAME = re.compile(
    r"palworld-(\d{8}-\d{6})(?:-(\d+))?-(auto|manual|restart|update|restore|edit|import|tools|version|season|pause|start|game|mended)\.zip"
)
REASONS = {
    "auto": "Scheduled",
    "manual": "Manual",
    "restart": "Before a restart",
    "update": "Before an update",
    "restore": "Before a restore",
    "edit": "Before editing",
    "import": "Before adding a world",
    "tools": "Before World tools",
    "version": "Before a version change",
    "season": "The end of a season",
    "pause": "When the server was paused",
    "start": "Starting world",
    FROM_GAME: "Made by Palworld",
    MENDED: "The rest of a damaged backup",
}
# What somebody asked for. It is never deleted to make room.
WANTED = {"manual", "season", "pause", "start", FROM_GAME, MENDED}
MAX_RESTORE = 200 * 1024**3


class BackupError(RuntimeError):
    """A backup or restore that did not work, in words the user can read."""

    pass


@dataclass(frozen=True, slots=True)
class Backup:
    """One backup file and what is known about it."""

    pthLocation: Path
    dblMadeAt: float
    strReason: str
    intSize: int

    @property
    def label(self) -> str:
        """Why the backup was made, in words."""
        return REASONS.get(self.strReason, "Backup")


def read_name(strName: str) -> tuple[float, str] | None:
    """When a backup was made and why, out of the name of its file. None when this app did not make it."""
    mchFound = _NAME.fullmatch(strName)
    if not mchFound:
        return None
    try:
        dblMade = datetime.strptime(mchFound[1], "%Y%m%d-%H%M%S").timestamp()
    except ValueError:
        return None
    return dblMade + int(mchFound[2] or 0) / 1000, mchFound[3]


def list_backups(pthFolder: Path) -> list[Backup]:
    """Newest first. Files this app did not make are ignored."""
    lstFound = []
    try:
        lstEntries = list(pthFolder.iterdir())
    except OSError:
        return []
    for pthEntry in lstEntries:
        if tupIs := read_name(pthEntry.name):
            with contextlib.suppress(OSError):
                lstFound.append(Backup(pthEntry, *tupIs, pthEntry.stat().st_size))
    return sorted(lstFound, key=lambda objBackup: objBackup.dblMadeAt, reverse=True)


def _files(pthWorld: Path) -> list[Path]:
    """Everything in the world except the game's own nested backups."""
    lstResult = []
    for strFolder, lstNames, lstFiles in os.walk(pthWorld):
        if Path(strFolder) == pthWorld:
            lstNames[:] = [strName for strName in lstNames if strName.lower() != "backup"]
        lstResult += [Path(strFolder) / strName for strName in lstFiles]
    return sorted(lstResult)


def _add(filArchive: zipfile.ZipFile, pthSource: Path, strName: str) -> None:
    """Copy one file, reading again if the server changed it part-way through."""
    for intAttempt in range(5):
        objBefore = pthSource.stat()
        bytData = pthSource.read_bytes()
        objAfter = pthSource.stat()
        if (objBefore.st_mtime_ns, objBefore.st_size) == (objAfter.st_mtime_ns, objAfter.st_size) and len(
            bytData
        ) == objAfter.st_size:
            objInfo = zipfile.ZipInfo.from_file(pthSource, strName, strict_timestamps=False)
            objInfo.compress_type = zipfile.ZIP_DEFLATED
            filArchive.writestr(objInfo, bytData, compresslevel=3)
            return
        time.sleep(0.4 * (intAttempt + 1))
    raise BackupError(f"{pthSource.name} keeps changing. Try the backup again in a moment.")


def create(
    objLayout: ServerLayout,
    pthFolder: Path,
    strReason: str,
    objTask: Task,
    pthWorld: Path | None = None,
    *,
    pthCopy: Path | None = None,
) -> Backup:
    """Makes one backup of a world and checks it before it counts. Without a folder it is the active world.

    With ``pthCopy`` the world is taken from there: one of the copies that Palworld keeps beside it.
    """
    strWorldId = pthWorld.name if pthWorld else saves.active_world(objLayout)
    if pthWorld is None and strWorldId:
        pthWorld = objLayout.worlds / strWorldId
    if pthWorld is None or not (pthWorld / "Level.sav").is_file():
        lstCandidates = saves.list_worlds(objLayout)
        if len(lstCandidates) != 1:
            raise BackupError("There is no world to back up yet. Start the server once first.")
        pthWorld, strWorldId = lstCandidates[0].pthFolder, lstCandidates[0].strId
    pthFrom = pthCopy or pthWorld
    pthLevel = pthFrom / "Level.sav"
    if not pthLevel.is_file():
        raise BackupError("Palworld has already deleted this copy.")
    if pthLevel.stat().st_size == 0:
        raise BackupError("The world file is empty, so no backup was made. Your older backups are untouched.")

    pthFolder.mkdir(parents=True, exist_ok=True)
    lstFiles = [(pthItem, pthItem.relative_to(pthFrom)) for pthItem in _files(pthFrom)]
    if pthCopy is not None:
        # Palworld leaves some small files out of its copies. Without them the world would lose its own settings.
        setNames = {pthName for _, pthName in lstFiles}
        lstFiles += [
            (pthItem, Path(pthItem.name))
            for pthItem in sorted(pthWorld.glob("*.sav"))
            if pthItem.is_file() and Path(pthItem.name) not in setNames
        ]
    intTotal = sum(pthItem.stat().st_size for pthItem, _ in lstFiles if pthItem.exists())
    if shutil.disk_usage(pthFolder).free < intTotal + 256 * 1024**2:
        raise BackupError(f"There is not enough free space in {pthFolder} for a backup.")

    dtmStamp = datetime.now()
    strName = f"palworld-{dtmStamp:%Y%m%d-%H%M%S}-{strReason}.zip"
    intSerial = 0
    while (pthFolder / strName).exists():
        intSerial += 1
        strName = f"palworld-{dtmStamp:%Y%m%d-%H%M%S}-{intSerial}-{strReason}.zip"
    pthTarget = pthFolder / strName
    pthPartial = pthTarget.with_suffix(".partial")
    try:
        with zipfile.ZipFile(pthPartial, "w", zipfile.ZIP_DEFLATED, compresslevel=3) as filArchive:
            for intIndex, (pthItem, pthName) in enumerate(lstFiles):
                objTask.check()
                objTask.update(f"Backing up {pthItem.name}", intIndex * 90 / max(1, len(lstFiles)))
                try:
                    _add(filArchive, pthItem, f"world/{pthName.as_posix()}")
                except FileNotFoundError:
                    # Players' files can come and go while the server runs. The world file cannot.
                    if pthItem == pthLevel:
                        raise
            for pthExtra in (objLayout.world_settings, objLayout.user_settings):
                if pthExtra.is_file():
                    _add(filArchive, pthExtra, f"config/{pthExtra.name}")
            dicDetails = {
                "format": 1,
                "world": strWorldId,
                "made": dtmStamp.isoformat(timespec="seconds"),
                "reason": strReason,
            }
            filArchive.writestr(MANIFEST, json.dumps(dicDetails, indent=2))
        objTask.update("Checking the backup", 95)
        check(pthPartial)
        replace_with_retry(pthPartial, pthTarget)
    except (OSError, zipfile.BadZipFile) as excError:
        raise BackupError(f"The backup could not be written: {excError}") from excError
    finally:
        with contextlib.suppress(OSError):
            pthPartial.unlink()
    return Backup(pthTarget, dtmStamp.timestamp(), strReason, pthTarget.stat().st_size)


def check(pthLocation: Path) -> str:
    """Read the whole archive back. Returns the world ID, or raises when it is not usable."""
    try:
        with open_zip(pthLocation) as filArchive:
            setNames = set(filArchive.namelist())
            if "world/Level.sav" not in setNames or filArchive.getinfo("world/Level.sav").file_size == 0:
                raise BackupError("This backup has no world in it.")
            if strDamaged := filArchive.testzip():
                raise BackupError(f"This backup is damaged ({strDamaged}).")
            dicDetails = json.loads(filArchive.read(MANIFEST)) if MANIFEST in setNames else {}
    except (OSError, zipfile.BadZipFile, ValueError) as excError:
        raise BackupError("This backup cannot be opened.") from excError
    return str(dicDetails.get("world", ""))


def world_in(pthLocation: Path) -> str:
    """The ID of the world in a backup, without reading all of it."""
    try:
        with open_zip(pthLocation) as filArchive:
            return str(json.loads(filArchive.read(MANIFEST)).get("world", ""))
    except (OSError, zipfile.BadZipFile, KeyError, ValueError) as excError:
        raise BackupError("This backup cannot be opened.") from excError


def remove(pthBackup: Path) -> None:
    """Deletes one backup, and notes that it was this app."""
    ownwork.removed(pthBackup)
    pthBackup.unlink()


def starting_world(pthFolder: Path) -> Backup | None:
    """The backup a server begins with again and again, for events and lessons."""
    return next((objBackup for objBackup in list_backups(pthFolder) if objBackup.strReason == "start"), None)


def set_starting_world(pthFolder: Path, objChosen: Backup) -> None:
    """Makes a backup the starting world. There is one at a time, and the one before becomes a normal backup again."""
    for objBackup in list_backups(pthFolder):
        strReason = "start" if objBackup.pthLocation == objChosen.pthLocation else "manual"
        if strReason != objBackup.strReason and "start" in (strReason, objBackup.strReason):
            strName = objBackup.pthLocation.name.removesuffix(f"{objBackup.strReason}.zip")
            replace_with_retry(objBackup.pthLocation, pthFolder / f"{strName}{strReason}.zip")


def thin(pthFolder: Path, intKeepCount: int, intKeepDays: int) -> list[Path]:
    """Delete old backups by count and age. The newest one always stays, and so do yours."""
    lstBackups = [objBackup for objBackup in list_backups(pthFolder) if objBackup.strReason not in WANTED]
    dblOldest = time.time() - intKeepDays * 86400 if intKeepDays else 0.0
    lstRemoved = []
    for intIndex, objBackup in enumerate(lstBackups):
        if intIndex == 0 or (intIndex < intKeepCount and objBackup.dblMadeAt >= dblOldest):
            continue
        try:
            remove(objBackup.pthLocation)
            lstRemoved.append(objBackup.pthLocation)
        except OSError:
            logApp.warning("Could not delete the old backup %s", objBackup.pthLocation, exc_info=True)
    return lstRemoved


def count_wanted(pthFolder: Path) -> int:
    """How many backups somebody asked for. They stay until somebody deletes them."""
    return sum(objBackup.strReason in WANTED for objBackup in list_backups(pthFolder))


def make_room(pthFolder: Path, intWanted: int) -> int:
    """Deletes the oldest backups until so many bytes are free. The newest one always stays, and so do yours."""
    intFreed = 0
    for objBackup in [objOne for objOne in list_backups(pthFolder) if objOne.strReason not in WANTED][:0:-1]:
        if intFreed >= intWanted:
            break
        try:
            remove(objBackup.pthLocation)
            intFreed += objBackup.intSize
        except OSError:
            logApp.warning("Could not delete the old backup %s", objBackup.pthLocation, exc_info=True)
    return intFreed


def spread(pthFolder: Path) -> list[Path]:
    """Keep two days of everything, then one a day for a month, then one a month. Yours always stay."""
    dblNow = time.time()
    setKept: set[str] = set()
    lstRemoved = []
    for intIndex, objBackup in enumerate(list_backups(pthFolder)):
        dblAge = dblNow - objBackup.dblMadeAt
        if intIndex == 0 or objBackup.strReason in WANTED or dblAge < 2 * 86400:
            continue
        strSlot = datetime.fromtimestamp(objBackup.dblMadeAt).strftime("%Y-%m-%d" if dblAge < 31 * 86400 else "%Y-%m")
        if strSlot not in setKept:
            setKept.add(strSlot)
            continue
        try:
            remove(objBackup.pthLocation)
            lstRemoved.append(objBackup.pthLocation)
        except OSError:
            logApp.warning("Could not delete the old backup %s", objBackup.pthLocation, exc_info=True)
    return lstRemoved


def tidy(pthFolder: Path, objOptions: BackupSettings) -> None:
    """Deletes old backups in the way the user chose."""
    if objOptions.strKeep == "spread":
        spread(pthFolder)
    else:
        thin(pthFolder, objOptions.intKeepCount, objOptions.intKeepDays)


def copy_elsewhere(objBackup: Backup, pthFolder: Path) -> None:
    """A second copy, for example on another drive or in a synced folder."""
    pthFolder.mkdir(parents=True, exist_ok=True)
    pthPartial = pthFolder / f"{objBackup.pthLocation.name}.partial"
    try:
        shutil.copyfile(objBackup.pthLocation, pthPartial)
        check(pthPartial)
        replace_with_retry(pthPartial, pthFolder / objBackup.pthLocation.name)
    finally:
        with contextlib.suppress(OSError):
            pthPartial.unlink()


def safe_name(strName: str) -> PurePosixPath:
    """Refuses a name from a backup that points outside the world folder."""
    pthLocation = PurePosixPath(strName)
    if pthLocation.is_absolute() or ".." in pthLocation.parts or ":" in strName or "\\" in strName:
        raise BackupError("This backup contains an unsafe path and was not used.")
    return pthLocation


def restore(objLayout: ServerLayout, pthBackup: Path, objTask: Task) -> str:
    """Swap the backed-up world in. The caller has stopped the server and made a safety copy."""
    objTask.update("Checking the backup", 5)
    strWorldId = check(pthBackup) or saves.active_world(objLayout)
    if not saves.valid_id(strWorldId):
        raise BackupError("This backup does not say which world it belongs to.")
    pthTarget = objLayout.worlds / strWorldId
    pthStaging = objLayout.worlds / f".restoring-{strWorldId}"
    pthAside = objLayout.worlds / f".replaced-{strWorldId}"
    objLayout.worlds.mkdir(parents=True, exist_ok=True)
    recover(pthTarget, pthAside)
    shutil.rmtree(pthStaging, ignore_errors=True)
    try:
        with open_zip(pthBackup) as filArchive:
            lstMembers = [
                objItem
                for objItem in filArchive.infolist()
                if objItem.filename.startswith("world/") and not objItem.is_dir()
            ]
            intNeeded = sum(objItem.file_size for objItem in lstMembers)
            if intNeeded > MAX_RESTORE or shutil.disk_usage(objLayout.worlds).free < intNeeded + 256 * 1024**2:
                raise BackupError("There is not enough free space to restore this backup.")
            for intIndex, objItem in enumerate(lstMembers):
                objTask.check()
                objTask.update("Copying the world back", 10 + intIndex * 80 / len(lstMembers))
                pthRelative = safe_name(objItem.filename).relative_to("world")
                pthDestination = pthStaging.joinpath(*pthRelative.parts)
                pthDestination.parent.mkdir(parents=True, exist_ok=True)
                with filArchive.open(objItem) as filSource, pthDestination.open("wb") as filOutput:
                    shutil.copyfileobj(filSource, filOutput, 1024 * 1024)
        objTask.update("Switching worlds", 95, blnCanCancel=False)
        ownwork.turned(ownwork.WORLD)
        if pthTarget.exists():
            replace_with_retry(pthTarget, pthAside)
        try:
            replace_with_retry(pthStaging, pthTarget)
        except OSError:
            recover(pthTarget, pthAside)
            raise
        # This is noted as well, so the watch knows that the new world came from here.
        saves.set_active_world(objLayout, strWorldId)
        # The game's own rolling backups live inside the world folder, so carry them over.
        if (pthAside / "backup").is_dir() and not (pthTarget / "backup").exists():
            with contextlib.suppress(OSError):
                replace_with_retry(pthAside / "backup", pthTarget / "backup")
        shutil.rmtree(pthAside, ignore_errors=True)
    except OSError as excError:
        raise BackupError(f"The world could not be restored: {excError}") from excError
    finally:
        shutil.rmtree(pthStaging, ignore_errors=True)
    return strWorldId


def recover(pthTarget: Path, pthAside: Path) -> None:
    """Put the original world back if an earlier swap was interrupted."""
    if not pthAside.exists():
        return
    if pthTarget.exists():
        shutil.rmtree(pthAside, ignore_errors=True)
    else:
        replace_with_retry(pthAside, pthTarget)
