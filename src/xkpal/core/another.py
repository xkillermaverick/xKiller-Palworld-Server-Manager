"""One more server like this one: the same files, mods, settings and limits, with a new world and ports of its own.

Players, worlds, bans, backups, passwords for other services, bots and websites belong to one server, so they stay here.
"""

from __future__ import annotations

import copy
import shutil
import socket
from collections.abc import Iterator
from pathlib import Path
from typing import TYPE_CHECKING, Any

from . import ini, saves, ways
from .files import read_json, write_json
from .guard import Guard
from .linked import neighbours
from .paths import AppPaths, clean_profile, profiles
from .process import LaunchError
from .settings import AppSettings, PlanLimits, ServerSettings, SettingsStore, from_dict
from .trial.double import TrialError, copy_files, server_files
from .worldconfig import WorldConfig, make_password

if TYPE_CHECKING:
    from .engine import Engine
    from .tasks import Task

# The settings that come along. Everything that is not named here stays with its server.
PARTS = (
    *("objRestart", "objTimetable", "objCrash", "objBackup", "objSaveWatch", "objMemory", "objSleep", "objSize"),
    *("objMessages", "objServerUpdate", "objAddonUpdate", "objPieceUpdate", "objModStore", "objScanner", "objRules"),
    *("objWatch", "objInterface", "dicThemes"),
)
# Features that reach people or other services under the name of one server.
ALONE = frozenset(
    {
        *(
            "notifications",
            "discord_bot",
            "telegram_bot",
            "chat_commands",
            "assistant",
            "remote",
            "site",
            "websites",
            "games",
            "home_name",
        ),
        *("servers", "customers", "brand", "guests"),
    }
)
# What this app wrote down about the add-ons and mods in the server's folder.
RECORDS = ("addons.json", "mods.json")
WORLD_PORTS = ("RESTAPIPort", "RCONPort")
APART = 10  # The ports of two servers are so far from each other, so that each one keeps its own block.


def servers() -> Iterator[tuple[AppSettings, Path]]:
    """The settings of every server on this computer, and the folder with the app's files for it."""
    for strProfile in ("", *profiles()):
        objPaths = AppPaths.default(strProfile)
        varRead = read_json(objPaths.settings)
        if isinstance(varRead, dict):
            yield from_dict(AppSettings, varRead), objPaths.pthRoot


def _ports_of(objServer: ServerSettings) -> dict[str, int]:
    """Every port a server uses."""
    dicPorts = {"game": objServer.objLaunch.intPort}
    if not objServer.strFolder:
        return dicPorts
    objLayout = ways.layout(Path(objServer.strFolder), objServer.objWay)
    dicWorld = WorldConfig(objLayout, objLayout.pthRoot / "no-waiting-settings.json").raw()
    for strName in WORLD_PORTS:
        if (strWord := dicWorld.get(strName, "").strip()).isdecimal():
            dicPorts[strName] = int(strWord)
    objGuard = Guard(objLayout, objLayout.pthRoot / "no-waiting-paldefender.json")
    if objGuard.installed:
        dicPorts["guard"] = objGuard.line_port()
    return dicPorts


def _free(intPort: int) -> bool:
    """Says if no program on this computer uses a port now."""
    for objKind in (socket.SOCK_DGRAM, socket.SOCK_STREAM):
        with socket.socket(socket.AF_INET, objKind) as sckProbe:
            try:
                sckProbe.bind(("", intPort))
            except OSError:
                return False
    return True


def free_ports(objServer: ServerSettings) -> dict[str, int]:
    """Ports for one more server: those of this one, moved up until nobody else has them."""
    dicMine = _ports_of(objServer)
    setTaken = {intPort for objOne, _pthRoot in servers() for intPort in _ports_of(objOne.objServer).values()} | {
        *dicMine.values()
    }
    for intStep in range(APART, 20000, APART):
        dicNew = {strName: intPort + intStep for strName, intPort in dicMine.items()}
        if max(dicNew.values()) > 65535:
            break
        if not setTaken.intersection(dicNew.values()) and all(map(_free, dicNew.values())):
            return dicNew
    raise LaunchError("There are no free ports for another server.")


def settings_for(objFrom: AppSettings, pthFolder: Path, intPort: int) -> AppSettings:
    """The app's settings for the new server."""
    objNew = AppSettings()
    for strPart in PARTS:
        setattr(objNew, strPart, copy.deepcopy(getattr(objFrom, strPart)))
    objNew.dicFeatures = {strName: blnOn for strName, blnOn in objFrom.dicFeatures.items() if strName not in ALONE}
    objServer = objNew.objServer = copy.deepcopy(objFrom.objServer)
    objServer.strFolder, objServer.strHeld, objServer.objPlan = str(pthFolder), "", PlanLimits()
    objServer.objLaunch.intPort, objServer.objLaunch.intPublicPort = intPort, 0
    # A container with a name of its own belongs to the first server.
    objServer.objWay.strContainer = ""
    # Two servers that put their backups into one folder would delete each other's.
    objBackup = objNew.objBackup
    objBackup.strFolder = objBackup.strCopyTo = objBackup.strAway = objBackup.strAwayAddress = objBackup.strAwayUser = ""
    return objNew


def _moved(varWhat: Any, strFrom: str, strTo: str) -> Any:
    """The same notes with the new folder in them."""
    if isinstance(varWhat, dict):
        return {strName: _moved(varOne, strFrom, strTo) for strName, varOne in varWhat.items()}
    if isinstance(varWhat, list):
        return [_moved(varOne, strFrom, strTo) for varOne in varWhat]
    if isinstance(varWhat, str) and (varWhat == strFrom or varWhat.startswith((f"{strFrom}/", f"{strFrom}\\"))):
        return strTo + varWhat[len(strFrom) :]
    return varWhat


def check(strName: str, pthFolder: Path) -> str:
    """The safe form of the name. Raises LaunchError when the name or the folder cannot be used."""
    strClean = clean_profile(strName)
    if not strClean:
        raise LaunchError("Use letters and numbers in the name.")
    if strClean.casefold() in (strOne.casefold() for strOne in profiles()):
        raise LaunchError("There is a server with this name already.")
    if pthFolder.exists() and (not pthFolder.is_dir() or any(pthFolder.iterdir())):
        raise LaunchError("Choose an empty folder for the new server.")
    return strClean


def make(objEngine: Engine, strName: str, pthFolder: Path, objTask: Task) -> str:
    """Makes the server, and gives the name of its place in the app. Without success nothing is left of it."""
    strClean, objFrom = check(strName, pthFolder), objEngine.objLayout
    assert objFrom is not None
    dicPorts = free_ports(objEngine.settings.objServer)
    objTo = ways.layout(pthFolder, objEngine.settings.objServer.objWay)
    pthPlace = AppPaths.default(strClean).pthRoot
    try:
        lstFiles = list(server_files(objFrom.pthRoot))
        copy_files(objFrom.pthRoot, pthFolder, lstFiles, objTask, "Copying the server")
        objTask.update("Giving it its own settings", blnCanCancel=False)
        dicWorld = {"ServerName": ini.quote(strName.strip()), "AdminPassword": ini.quote(make_password())}
        dicWorld |= {strPort: str(dicPorts[strPort]) for strPort in WORLD_PORTS if strPort in dicPorts}
        dicWorld["PublicPort"] = str(dicPorts["game"])
        WorldConfig(objTo, pthFolder / "no-waiting-settings.json").write(dicWorld)
        saves.set_active_world(objTo, saves.new_id())
        objGuard = Guard(objTo, pthFolder / "no-waiting-paldefender.json")
        if objGuard.installed:
            # Each server has a key of its own, so nobody gets from one to the other.
            blnLine = objGuard.line_open()
            objGuard.close_line()
            objGuard.move_line(dicPorts["guard"])
            if blnLine:
                objGuard.open_line()
        neighbours.add(strClean)
        objStore = SettingsStore(AppPaths.default(strClean).settings)
        objStore.objValue = settings_for(objEngine.settings, pthFolder, dicPorts["game"])
        objStore.save()
        for strFile in RECORDS:
            if (varNotes := read_json(objEngine.objPaths.pthRoot / strFile)) is not None:
                write_json(pthPlace / strFile, _moved(varNotes, str(objFrom.pthRoot), str(pthFolder)))
        if objEngine.objPaths.presets.is_dir():
            shutil.copytree(objEngine.objPaths.presets, AppPaths.default(strClean).presets, dirs_exist_ok=True)
    except BaseException as excError:
        shutil.rmtree(pthFolder, ignore_errors=True)
        shutil.rmtree(pthPlace, ignore_errors=True)
        if isinstance(excError, TrialError):
            raise LaunchError(str(excError)) from excError
        raise
    return strClean
