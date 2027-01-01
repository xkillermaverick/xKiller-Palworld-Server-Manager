"""The world: its settings, its backups and its mods."""

from __future__ import annotations

import shutil
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ... import actions, backup, catalog, gamecopies, mods, presets
from ...backup import FROM_GAME, Backup, BackupError, check, list_backups
from ...catalog import Setting
from ...events import Kind
from ...files import replace_with_retry
from ...modstore.keeper import FILE
from ...tasks import Task
from ...text import when
from ...worlds import recall
from ...worlds.savefile import SaveError
from ..people import SiteError
from . import Asked, Route, text_of

if TYPE_CHECKING:
    from pathlib import Path

    from ...layout import ServerLayout
    from ...modstore.keeper import Origin
    from ...worldconfig import WorldConfig
    from ..host import Caller, Host

WEEK = 7 * 86400
# Passwords, and what the app needs to reach the server. A mistake here would lock the app out, so it is left to the app.
CLOSED = catalog.SECRET_KEYS | {
    "RESTAPIEnabled",
    "RESTAPIPort",
    "RCONEnabled",
    "RCONPort",
    "PublicIP",
    "PublicPort",
    "BanListURL",
    "bUseAuth",
}


def _world(objHost: Host) -> WorldConfig:
    """The settings of the server on this computer."""
    if objHost.objEngine.objWorld is None:
        raise SiteError("There is no server on this computer.")
    return objHost.objEngine.objWorld


def _layout(objHost: Host) -> ServerLayout:
    """The folders of the server on this computer."""
    if objHost.objEngine.objLayout is None:
        raise SiteError("There is no server on this computer.")
    return objHost.objEngine.objLayout


# Settings


def _known(objWorld: WorldConfig) -> list[Setting]:
    """Every setting that can be shown, also those of a newer server."""
    return [objOne for objOne in objWorld.settings() if objOne.strKey not in CLOSED]


def _shown(objSetting: Setting, strRaw: str) -> Any:
    """A value in the form a page can show."""
    varValue = catalog.to_python(objSetting, strRaw)
    # 1.0 and 0.1 instead of 1.000000 and 0.100000.
    return round(varValue, 6) if isinstance(varValue, float) else varValue


def settings(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """Every world setting with its words, its limits and its value."""
    objWorld = _world(objHost)
    dicValues, dicUsual = objWorld.raw(), objWorld.defaults()
    setWaiting = set(objWorld.pending())
    dicRows: dict[str, list[dict[str, Any]]] = {strGroup: [] for strGroup, _strTitle in catalog.GROUPS}
    for objOne in _known(objWorld):
        strUsual = dicUsual.get(objOne.strKey, objOne.strDefault)
        dicRows.setdefault(objOne.strGroup, []).append(
            {
                "key": objOne.strKey,
                "type": str(objOne.enmType),
                "label": objOne.strLabel,
                "help": objOne.strHelp,
                "value": _shown(objOne, dicValues.get(objOne.strKey, strUsual)),
                "usual": _shown(objOne, strUsual),
                "least": objOne.dblMinimum,
                "most": objOne.dblMaximum,
                "unit": objOne.strUnit,
                "choices": objOne.tupChoices or None,
                "waiting": objOne.strKey in setWaiting,
            }
        )
    return {
        "groups": [
            {"id": strGroup, "title": strTitle, "settings": dicRows[strGroup]}
            for strGroup, strTitle in catalog.GROUPS
            if dicRows[strGroup]
        ],
        "platforms": catalog.PLATFORMS,
    }


def change_settings(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Changes settings. Every value is checked before the first one is written."""
    varValues = dicAsked.get("values")
    if not isinstance(varValues, dict) or not varValues or len(varValues) > 300:
        raise SiteError("Nothing was changed.")
    dicKnown = {objOne.strKey: objOne for objOne in _known(_world(objHost))}
    dicChanges: dict[str, str] = {}
    for strKey, varValue in varValues.items():
        objSetting = dicKnown.get(strKey)
        if objSetting is None:
            raise SiteError(f"{str(strKey)[:60]} cannot be changed here.")
        if isinstance(varValue, dict) or len(str(varValue)) > 20000:
            raise SiteError(f"{objSetting.strLabel} has a value that cannot be used.")
        try:
            dicChanges[strKey] = catalog.to_raw(objSetting, varValue)
        except TypeError as excError:
            raise SiteError(f"{objSetting.strLabel} has a value that cannot be used.") from excError
    actions.check_plan(objCaller.objPerson, dicChanges)
    blnNow = objHost.do(objCaller, lambda: objHost.objEngine.change_world_settings(dicChanges))
    return {"said": "Saved." if blnNow else "Saved. It counts after the next restart."}


def sets(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> list[dict[str, str]]:
    """The presets of the app and the ones saved here."""
    lstAll = [*presets.BUILT_IN, *presets.saved(objHost.objEngine.objPaths.presets)]
    return [{"name": objOne.strName, "help": objOne.strHelp} for objOne in lstAll]


# Backups


def _all_copies(objHost: Host) -> list[Backup]:
    """The backups of this app and the copies that Palworld makes, the newest first."""
    lstAll = [*list_backups(objHost.objEngine.backup_folder), *gamecopies.active(objHost.objEngine.objLayout)]
    return sorted(lstAll, key=lambda objOne: objOne.dblMadeAt, reverse=True)


def _backup(objHost: Host, strName: str) -> Backup:
    """One backup by its name. Only names from the list itself count."""
    for objBackup in _all_copies(objHost):
        if objBackup.pthLocation.name == strName:
            return objBackup
    raise SiteError("That backup is not there any more.")


def _of_palworld(objBackup: Backup) -> bool:
    """If this is still the game's own folder. One that was kept is a file like every other backup."""
    return objBackup.strReason == FROM_GAME and objBackup.pthLocation.is_dir()


def _file(objHost: Host, dicAsked: Asked) -> Backup:
    """One backup of this app, which is a file. Palworld's own are folders."""
    objBackup = _backup(objHost, text_of(dicAsked, "id"))
    if _of_palworld(objBackup):
        raise SiteError("Keep this copy first. Then it can be downloaded.")
    return objBackup


def backups(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> list[dict[str, Any]]:
    """Every backup, the newest first."""
    return [
        {
            "id": objOne.pthLocation.name,
            "at": objOne.dblMadeAt,
            "why": objOne.label,
            "size": objOne.intSize,
            "game": _of_palworld(objOne),
            "start": objOne.strReason == "start",
        }
        for objOne in _all_copies(objHost)
    ]


def keep(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Keeps a copy of Palworld as a backup of this app, because Palworld deletes it after a while."""
    objBackup = _backup(objHost, text_of(dicAsked, "id"))
    if not _of_palworld(objBackup):
        raise SiteError("This backup is kept already.")
    objHost.do(objCaller, lambda: objHost.objEngine.keep_copy(objBackup))
    return {"said": "Keeping the copy."}


def whole(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> dict[str, bool]:
    """Says if a backup can be read from end to end."""
    try:
        check(_file(objHost, dicAsked).pthLocation)
    except BackupError:
        return {"whole": False}
    return {"whole": True}


def rest(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Saves what can still be read of a damaged backup, as a new one."""
    objBackup = _file(objHost, dicAsked)
    return objHost.do(objCaller, lambda: objHost.objEngine.mend(objBackup))


def restore(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Puts a backup back. The world as it is now is backed up first."""
    objBackup = _backup(objHost, text_of(dicAsked, "id"))
    objHost.do(objCaller, lambda: objHost.objEngine.restore(objBackup))
    return {"said": "Restoring the backup."}


def begin_with(objHost: Host, objCaller: Caller, dicAsked: Asked) -> None:
    """Makes a backup the starting world, which the timetable can put back."""
    objBackup = _backup(objHost, text_of(dicAsked, "id"))
    if _of_palworld(objBackup):
        raise SiteError("Keep this copy first.")
    backup.set_starting_world(objHost.objEngine.backup_folder, objBackup)
    objHost.note(objCaller, "Starting world chosen", f"From the backup made {when(objBackup.dblMadeAt, blnInside=True)}")


def _which(objHost: Host, strServer: str, dicAsked: Asked) -> str:
    """Which backup is meant, for the second person."""
    strId = text_of(dicAsked, "id", 120)
    if strServer != objHost.objShares.strOwn:
        return f"Restore {strId} on {objHost.objShares.title(strServer)}"
    return f"Restore the backup from {when(_backup(objHost, strId).dblMadeAt, blnInside=True)}"


def backup_file(objHost: Host, objCaller: Caller, dicAsked: Asked) -> Path:
    """A backup to keep somewhere else."""
    objBackup = _file(objHost, dicAsked)
    objHost.note(objCaller, "A backup was downloaded", objBackup.pthLocation.name, Kind.NOTE)
    return objBackup.pthLocation


def may_bring(objHost: Host, strName: str) -> None:
    """Refuses a name that no backup of this app has, and one that is here already."""
    if backup.read_name(strName) is None:
        raise SiteError("This is no backup of this app. Its name tells when it was made, so it has to stay.")
    if (objHost.objEngine.backup_folder / strName).exists():
        raise SiteError("This backup is here already.")


def take_backup(objHost: Host, objCaller: Caller, pthFile: Path, strName: str) -> dict[str, str]:
    """Puts a backup from elsewhere beside the others. One that cannot be read never gets there."""
    may_bring(objHost, strName)
    check(pthFile)
    pthFolder = objHost.objEngine.backup_folder
    pthFolder.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(pthFile, pthFolder / f"{strName}.part")
    replace_with_retry(pthFolder / f"{strName}.part", pthFolder / strName)
    objHost.note(objCaller, "A backup was added", strName, Kind.NOTE)
    return {"id": strName, "said": "The backup was added."}


# One player


def _recalls(objHost: Host, objCaller: Caller) -> list[float]:
    """When somebody without the save editor brought a player back in the last week."""
    if objCaller.objPerson.may("edit"):
        return []
    return [dblAt for dblAt in objHost.options.lstRecalled if dblAt > time.time() - WEEK]


def recalls_left(objHost: Host, objCaller: Caller, _dicAsked: Asked) -> dict[str, int | None]:
    """How often one player may still come back this week. Without a number there is no limit."""
    if objCaller.objPerson.may("edit"):
        return {"most": None, "left": None}
    intMost = objHost.options.intRecalls
    return {"most": intMost, "left": max(0, intMost - len(_recalls(objHost, objCaller)))}


def everybody(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> list[dict[str, Any]]:
    """Everybody in the world, to choose from."""
    try:
        lstPeople = objHost.objEngine.objEditing.everybody()
    except SaveError as excWhy:
        raise SiteError(str(excWhy)) from excWhy
    return [{"id": strId, "name": strName, "level": intLevel} for strId, strName, intLevel in lstPeople]


def copies_with(objHost: Host, _objCaller: Caller, dicAsked: Asked) -> list[dict[str, Any]]:
    """The older copies of the world that a player is in."""
    try:
        lstCopies = objHost.objEngine.objEditing.own_copies(text_of(dicAsked, "id"))
    except SaveError as excWhy:
        raise SiteError(str(excWhy)) from excWhy
    return [{"id": objCopy.pthFrom.name, "at": objCopy.dblMadeAt} for objCopy in lstCopies]


def bring_back(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Brings one player back out of an older copy. Things could be made twice that way, so there is a limit."""
    varParts = dicAsked.get("parts")
    if not isinstance(varParts, list) or not varParts or not all(strPart in recall.PARTS for strPart in varParts):
        raise SiteError("That was not understood.")
    if recalls_left(objHost, objCaller, dicAsked)["left"] == 0:
        raise SiteError("That was often enough for this week.")
    strCopy, strPlayer = text_of(dicAsked, "copy"), text_of(dicAsked, "id")
    objEditing = objHost.objEngine.objEditing
    try:
        objHost.do(objCaller, lambda: objEditing.recall_now(strCopy, strPlayer, set(varParts)))
    except SaveError as excWhy:
        raise SiteError(str(excWhy)) from excWhy
    if not objCaller.objPerson.may("edit"):
        objHost.options.lstRecalled = [*_recalls(objHost, objCaller), time.time()]
        objHost.objEngine.save_settings()
    return {"said": "Changing the world"}


# Mods


def _mod(objHost: Host, dicAsked: Asked) -> mods.Mod:
    """One mod from the list."""
    strId = text_of(dicAsked, "id")
    for objMod in mods.list_mods(_layout(objHost)):
        if mod_id(objHost, objMod) == strId:
            return objMod
    raise SiteError("That mod is not there any more.")


def mod_id(objHost: Host, objMod: mods.Mod) -> str:
    """Points at a mod without giving away where the server is."""
    pthRoot = _layout(objHost).pthRoot
    pthPlace = objMod.pthLocation
    return pthPlace.relative_to(pthRoot).as_posix() if pthPlace.is_relative_to(pthRoot) else pthPlace.name


def list_mods(objHost: Host, _objCaller: Caller, _dicAsked: Asked) -> dict[str, Any]:
    """Every mod that is installed. One from a website says which it is there, and if there is a newer one."""
    objLayout, objStore = _layout(objHost), objHost.objEngine.objFeatures.get("mod_store")
    dicNewer = {objKept.strId: objFile.strVersion for objKept, objFile in objStore.newer()} if objStore is not None else {}
    dicKept = {
        objMod.pthLocation: objShown.objKept
        for objShown in objHost.objEngine.shown_mods()
        for objMod in objShown.tupMods
        if objStore is not None and objShown.objKept is not None and objShown.objKept.strSource != FILE
    }
    return {
        "allowed": mods.mods_allowed(objLayout),
        "mods": [
            {
                "id": mod_id(objHost, objMod),
                "name": objMod.strName,
                "kind": objMod.strKind,
                "version": objMod.strVersion,
                "author": objMod.strAuthor,
                "on": objMod.blnEnabled,
                "switch": objMod.can_switch,
                "fixed": objMod.strKind in ("Mod loader", "Anti-cheat"),
                "ready": objMod.blnServerReady,
                "at": [objKept.strSource, objKept.strMod] if objKept is not None else None,
                "newer": dicNewer.get(objKept.strId) if objKept is not None else None,
            }
            for objMod in mods.list_mods(objLayout)
            for objKept in [dicKept.get(objMod.pthLocation)]
        ],
    }


def switch_mod(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Turns a mod on or off, or all of them when none is named."""
    blnOn = dicAsked.get("on") is True
    objLayout = _layout(objHost)
    if not text_of(dicAsked, "id"):
        mods.set_mods_allowed(objLayout, blnOn)
        objHost.note(objCaller, f"Mods were turned {'on' if blnOn else 'off'}", strKind=Kind.SETTING)
        return {"said": "Saved. It counts after the next restart."}
    objMod = _mod(objHost, dicAsked)
    if not objMod.can_switch:
        raise SiteError("This one cannot be turned off here.")
    try:
        mods.switch(objLayout, objMod, blnOn)
    except ValueError as excError:
        raise SiteError(str(excError)) from excError
    objHost.note(objCaller, f"{objMod.strName} was turned {'on' if blnOn else 'off'}", strKind=Kind.SETTING)
    return {"said": "Saved. It counts after the next restart."}


def remove_mod(objHost: Host, objCaller: Caller, dicAsked: Asked) -> dict[str, str]:
    """Takes a mod out. A server that runs restarts without it."""
    objMod, objEngine, objTask = _mod(objHost, dicAsked), objHost.objEngine, None
    objStore, objKept = (
        objEngine.objFeatures.get("mod_store"),
        objEngine.objMods.holder(_layout(objHost), objMod.pthLocation),
    )

    def work() -> Task:
        """Takes it out in the name of the caller."""
        nonlocal objTask
        objTask = objEngine.uninstall_mod(objMod)
        if objStore is not None and objKept is not None:
            objStore.dicTasks[objKept.strSource, objKept.strMod] = objTask
        return objTask

    dicSaid = objHost.do(objCaller, work)
    if objEngine.objSnapshot.running or objTask is None or not objTask.objFinished.wait(10):
        return dicSaid
    if objTask.strProblem:
        raise SiteError(objTask.strProblem)
    return {"said": f"{objMod.strName} was removed."}


def take_mod(objHost: Host, objCaller: Caller, pthFile: Path, objFrom: Origin, strReplaces: str) -> dict[str, str]:
    """Puts an uploaded mod in the server. The scanner looked at it before."""
    strSaid = ""

    def work() -> None:
        """Adds it in the name of the caller."""
        nonlocal strSaid
        strSaid = objHost.objEngine.add_mod(pthFile, objFrom, strReplaces=strReplaces)

    try:
        objHost.do(objCaller, work)
    except ValueError as excError:
        raise SiteError(str(excError)) from excError
    return {"said": strSaid}


ROUTES = (
    Route("GET", "/api/settings", settings, "settings", "world"),
    Route("POST", "/api/settings", change_settings, "settings", "world"),
    Route("GET", "/api/presets", sets, "settings", "world"),
    Route("GET", "/api/backups", backups, "save", "backups"),
    Route("POST", "/api/backups/restore", restore, "world", "backups", blnProof=True, fncSecond=_which),
    Route("POST", "/api/backups/keep", keep, "save", "backups"),
    Route("POST", "/api/backups/start", begin_with, "world", "backups"),
    Route("POST", "/api/backups/check", whole, "save", "backups"),
    Route("POST", "/api/backups/mend", rest, "save", "backups"),
    Route("GET", "/api/backups/file", backup_file, "world", "backups"),
    Route("GET", "/api/recall", recalls_left, "world", "backups"),
    Route("GET", "/api/recall/people", everybody, "world", "backups"),
    Route("GET", "/api/recall/copies", copies_with, "world", "backups"),
    Route("POST", "/api/recall", bring_back, "world", "backups", blnProof=True),
    Route("GET", "/api/mods", list_mods, "mods", "mods"),
    Route("POST", "/api/mods/switch", switch_mod, "mods", "mods"),
    Route("POST", "/api/mods/remove", remove_mod, "mods", "mods"),
)
