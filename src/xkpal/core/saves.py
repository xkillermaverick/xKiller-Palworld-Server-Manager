"""Lists the worlds in a server folder and picks which one the server loads."""

from __future__ import annotations

import re
import secrets
import shutil
from dataclasses import dataclass
from pathlib import Path

from . import ini
from .files import folder_size, replace_with_retry
from .layout import ServerLayout
from .power import copy_file
from .tasks import Task

USER_SECTION = "/Script/Pal.PalGameLocalSettings"
_WORLD_ID = re.compile(r"[0-9A-Fa-f]{32}")


@dataclass(frozen=True, slots=True)
class World:
    """One world in the server folder."""

    strId: str
    pthFolder: Path
    blnActive: bool
    intSize: int
    intPlayers: int
    dblSavedAt: float


def active_world(objLayout: ServerLayout) -> str:
    """The ID of the world the server loads."""
    return ini.read_simple(objLayout.user_settings, "DedicatedServerName") or ""


def valid_id(strText: str) -> bool:
    """Says if this can be a world's ID."""
    return bool(_WORLD_ID.fullmatch(strText))


def new_id() -> str:
    """Makes an ID for a new world."""
    return secrets.token_hex(16).upper()


def list_worlds(objLayout: ServerLayout) -> list[World]:
    """Every world in the server folder, the active one first."""
    strCurrent = active_world(objLayout).lower()
    lstWorlds = []
    try:
        lstFolders = [pthFolder for pthFolder in objLayout.worlds.iterdir() if pthFolder.is_dir()]
    except OSError:
        return []
    for pthFolder in lstFolders:
        pthLevel = pthFolder / "Level.sav"
        try:
            dblSavedAt = pthLevel.stat().st_mtime
        except OSError:
            continue
        intPlayers = sum(1 for pthItem in (pthFolder / "Players").glob("*.sav") if not pthItem.stem.endswith("_dps"))
        lstWorlds.append(
            World(
                pthFolder.name,
                pthFolder,
                pthFolder.name.lower() == strCurrent,
                folder_size(pthFolder),
                intPlayers,
                dblSavedAt,
            )
        )
    return sorted(lstWorlds, key=lambda objWorld: (not objWorld.blnActive, -objWorld.dblSavedAt))


def import_world(objLayout: ServerLayout, pthSource: Path, objTask: Task) -> str:
    """Copy a world folder in and return its ID. The original is never changed."""
    if (pthSource / "Level.sav").is_file():
        pass
    elif len(lstFound := [pthItem.parent for pthItem in pthSource.glob("*/Level.sav")]) == 1:
        pthSource = lstFound[0]
    else:
        raise ValueError("Choose the folder that has Level.sav in it.")
    if pthSource.resolve().is_relative_to(objLayout.worlds.resolve()):
        raise ValueError("That world is already on this server.")
    strWorldId = pthSource.name.upper() if valid_id(pthSource.name) else new_id()
    if (objLayout.worlds / strWorldId).exists():
        strWorldId = new_id()
    intSize = folder_size(pthSource)
    objLayout.worlds.mkdir(parents=True, exist_ok=True)
    if shutil.disk_usage(objLayout.worlds).free < intSize + 256 * 1024**2:
        raise ValueError("There is not enough free space for this world.")
    pthStaging = objLayout.worlds / f".adding-{strWorldId}"
    shutil.rmtree(pthStaging, ignore_errors=True)
    try:
        objTask.update("Copying the world")
        shutil.copytree(
            pthSource,
            pthStaging,
            ignore=lambda strFolder, lstNames: ["backup"] if Path(strFolder) == pthSource else [],
            copy_function=copy_file,
        )
        replace_with_retry(pthStaging, objLayout.worlds / strWorldId)
    finally:
        shutil.rmtree(pthStaging, ignore_errors=True)
    return strWorldId


def set_options_aside(pthWorld: Path) -> None:
    """A co-op world can carry its own settings, which win over the server's. Renamed, not deleted."""
    pthSource = pthWorld / "WorldOption.sav"
    replace_with_retry(pthSource, pthSource.with_name("WorldOption.sav.aside"))


def set_active_world(objLayout: ServerLayout, strWorldId: str) -> None:
    """The server must be stopped, because it writes this file again when it closes."""
    if not valid_id(strWorldId):
        raise ValueError("A world ID is 32 letters and numbers.")
    ini.write_simple(objLayout.user_settings, USER_SECTION, "DedicatedServerName", strWorldId)
