"""The copies of the world that Palworld makes by itself, and how they go together with the backups of this app.

Palworld keeps about 30 of them in a folder inside the world: some a few seconds old, some from every hour and every day.
They are quick to go back to, but they are gone when the world's disk is. Backups of this app can be on another disk.
"""

from __future__ import annotations

import contextlib
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

from . import disks, saves
from .backup import FROM_GAME, Backup, BackupError
from .files import folder_size
from .layout import ServerLayout

if TYPE_CHECKING:
    from .engine import Engine

# The world setting that turns them on, and the feature of this app that does the same job.
SETTING, FEATURE = "bIsUseBackupSaveData", "backups"
# Who makes backups.
BOTH, APP, GAME, NOBODY = "both", "app", "game", "nobody"
_LEVEL = "Level.sav"
_STAMP = "%Y.%m.%d-%H.%M.%S"


def list_copies(pthWorld: Path) -> list[Backup]:
    """The copies beside one world, the newest first. One without a world in it is left out."""
    lstFound = []
    for pthLevel in (pthWorld / "backup").glob(f"world/*/{_LEVEL}"):
        with contextlib.suppress(OSError):
            objFile = pthLevel.stat()
            if objFile.st_size:
                dblMadeAt = _made_at(pthLevel.parent.name, objFile.st_mtime)
                lstFound.append(Backup(pthLevel.parent, dblMadeAt, FROM_GAME, folder_size(pthLevel.parent)))
    return sorted(lstFound, key=lambda objCopy: objCopy.dblMadeAt, reverse=True)


def _made_at(strFolder: str, dblWritten: float) -> float:
    """When a copy was made. Its folder has the time as its name, in world time or in that of this computer."""
    try:
        dtmNamed = datetime.strptime(strFolder, _STAMP)
    except ValueError:
        return dblWritten
    # The file in it was written at nearly the same moment, which tells the two apart.
    return min((dtmNamed.replace(tzinfo=UTC).timestamp(), dtmNamed.timestamp()), key=lambda dblOne: abs(dblOne - dblWritten))


def active(objLayout: ServerLayout | None) -> list[Backup]:
    """The copies of the world the server loads."""
    strWorldId = saves.active_world(objLayout) if objLayout is not None else ""
    return list_copies(objLayout.worlds / strWorldId) if objLayout is not None and saves.valid_id(strWorldId) else []


def world_of(objCopy: Backup) -> Path:
    """The world a copy belongs to."""
    pthWorld = objCopy.pthLocation.parents[2]
    if not saves.valid_id(pthWorld.name):
        raise BackupError("This copy does not say which world it belongs to.")
    return pthWorld


def check(objCopy: Backup) -> None:
    """Opens every file of a copy, or says which one does not open."""
    from .worlds.savefile import SaveError, open_file

    lstFiles = [pthFile for pthFile in objCopy.pthLocation.rglob("*.sav") if pthFile.is_file()]
    if not any(pthFile.name == _LEVEL for pthFile in lstFiles):
        raise BackupError("Palworld has already deleted this copy.")
    for pthFile in lstFiles:
        try:
            open_file(pthFile)
        except SaveError as excError:
            raise BackupError(f"This copy is damaged ({pthFile.name}).") from excError


# Who makes backups


def makers(objEngine: Engine) -> str:
    """Who makes backups now. A change that waits for the next start already counts."""
    blnApp = bool(objEngine.settings.dicFeatures.get(FEATURE))
    objWorld = objEngine.objWorld
    # Without a line in the file Palworld makes them.
    blnGame = objWorld is not None and objWorld.raw().get(SETTING, "True").strip().lower() != "false"
    return BOTH if blnApp and blnGame else APP if blnApp else GAME if blnGame else NOBODY


def waits(objEngine: Engine) -> bool:
    """Says if Palworld only follows the choice when the server starts again."""
    return objEngine.objWorld is not None and SETTING in objEngine.objWorld.dicWaiting


def choose(objEngine: Engine, strMakers: str) -> bool:
    """Lets only the chosen ones make backups. False when Palworld follows with the next start of the server."""
    blnApp, blnGame = strMakers in {BOTH, APP}, strMakers in {BOTH, GAME}
    blnNow = True
    if blnGame != (makers(objEngine) in {BOTH, GAME}):
        blnNow = objEngine.change_world_settings({SETTING: str(blnGame)})
    if blnApp != bool(objEngine.settings.dicFeatures.get(FEATURE)):
        objEngine.settings.dicFeatures[FEATURE] = blnApp
        objEngine.save_settings()
    return blnNow


def better_place(objEngine: Engine) -> Path | None:
    """A folder on another disk for the backups of this app. It is the one they are in, when that is right already."""
    objLayout = objEngine.objLayout
    blnApart = disks.apart(objLayout.pthRoot, objEngine.backup_folder) if objLayout is not None else None
    if blnApart is None or objLayout is None:
        return None
    if blnApart:
        return objEngine.backup_folder
    pthDrive = disks.roomiest_other(objLayout.pthRoot)
    return pthDrive / "Palworld backups" if pthDrive is not None else None
