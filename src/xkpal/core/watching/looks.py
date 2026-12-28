"""The looks of the protection watch at what belongs to the server and to this app, one function for each part.

Each one compares what is there with what was there last time, writes down the new state, and says what is odd. It gets
a Glance with everything it needs. Whether this app did it is known there too, so no look has to think about that.
To watch one more thing, write a look and put it into LOOKS.
"""

from __future__ import annotations

import hashlib
import hmac
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

from .. import catalog, ini, ownwork, saves
from ..guard import GuardError
from ..text import count
from ..worlds import clean
from ..worlds.savefile import begins_well
from .belongings import Doubt, Glance

SETTINGS, WORLD, BACKUPS, OWN, PLUGINS = ownwork.SETTINGS, ownwork.WORLD, "backups", "own", ownwork.PLUGINS
BANS = "bans"
# Above this many, one line says it for all of them.
_MANY = 4
# A drive with another kind of time shows whole hours of difference when the clocks change.
_HOUR = 3600 * 10**9
_SLACK = 3 * 10**9
_OWN_WORDS = {
    "settings.json": (
        "This app's settings",
        "It holds what is turned on and who may do what. Check that it is still right.",
        "choices",
    ),
    "secrets.json": ("This app's kept passwords", "Somebody tried to change them. If in doubt, set them again.", "server"),
    "linked.json": ("The list of linked managers", "It says which other computers this app trusts.", "servers"),
    "site/people.json": (
        "The accounts of the control panel",
        "Somebody may have given themselves an account or more rights. Look through the list.",
        "remote:own",
    ),
    "site/managers.json": (
        "The list of managers that may link themselves",
        "Somebody may have let another computer in. Look through the list.",
        "remote:own",
    ),
}


# Settings and lists


def _mark(objGlance: Glance, strValue: str) -> str:
    """A secret value as a mark. It shows that the value is another one, and not what it is."""
    return "#" + hmac.new(objGlance.objSeen.strSalt.encode(), strValue.encode(), hashlib.sha256).hexdigest()[:24]


def _plain(varValue: Any) -> str:
    """A value in one way of writing, because the server writes 1 as 1.000000."""
    if isinstance(varValue, bool):
        return "on" if varValue else "off"
    if isinstance(varValue, int | float):
        return f"{varValue:g}"
    if isinstance(varValue, list):
        return ", ".join(sorted(map(_plain, varValue)))
    if isinstance(varValue, dict):
        return ", ".join(f"{strKey} {_plain(varOne)}" for strKey, varOne in sorted(varValue.items()))
    return str(varValue)


def _values(objGlance: Glance) -> dict[str, str]:
    """Every setting in the server's files, with the file it is in before its name."""
    objEngine = objGlance.objEngine
    dicNow: dict[str, str] = {}
    if objEngine.objWorld is not None:
        for strKey, strRaw in objEngine.objWorld.found().dicValues.items():
            objSetting = catalog.BY_KEY.get(strKey)
            strValue = _plain(catalog.to_python(objSetting, strRaw)) if objSetting else ini.unquote(strRaw)
            dicNow[f"world/{strKey}"] = _mark(objGlance, strValue) if strKey in catalog.SECRET_KEYS else strValue
    if objEngine.objGuard is not None and objEngine.objGuard.installed:
        try:
            for strKey, varValue in objEngine.objGuard.file().items():
                # Its file can hold passwords and addresses, so none of its values are kept.
                dicNow[f"guard/{strKey}"] = _mark(objGlance, _plain(varValue))
        except GuardError:
            pass
    return dicNow


def settings(objGlance: Glance) -> Iterator[Doubt]:
    """World settings and PalDefender's settings that somebody else changed. New settings of an update are learned."""
    objSeen, dicNow = objGlance.objSeen, _values(objGlance)
    dicBefore, objSeen.dicSettings = objSeen.dicSettings, dicNow
    if objGlance.blnLearn:
        return
    if any(strKey.startswith("world/") for strKey in dicBefore) and not any(
        strKey.startswith("world/") for strKey in dicNow
    ):
        yield Doubt(
            f"{SETTINGS}:file",
            "The world settings are gone",
            "The server starts with the standard ones, and without an admin password. Go back to an earlier copy or save them again.",
            "world",
        )
        return
    lstChanged = [strKey for strKey, strValue in dicNow.items() if dicBefore.get(strKey, strValue) != strValue]
    for strKey in lstChanged:
        strFile, _, strName = strKey.partition("/")
        if strFile == "guard":
            yield Doubt(
                f"{SETTINGS}:{strKey}",
                "PalDefender's settings were changed outside this app",
                f"The setting is called {strName}. If you edited the file yourself, all is well.",
                "paldefender",
            )
            continue
        strLabel = catalog.BY_KEY[strName].strLabel if strName in catalog.BY_KEY else strName
        strWords = "It is another one now. If you did not change it, set a new one."
        if strName not in catalog.SECRET_KEYS:
            strWas, strIs = (strValue[:60] or "nothing" for strValue in (dicBefore[strKey], dicNow[strKey]))
            strWords = f"It went from {strWas} to {strIs}."
        yield Doubt(f"{SETTINGS}:{strKey}", f"{strLabel} was changed outside this app", strWords, f"world:{strName}")


def bans(objGlance: Glance) -> Iterator[Doubt]:
    """Bans that somebody else lifted. New ones are no danger."""
    objSeen, lstNow = objGlance.objSeen, objGlance.objEngine.banned()
    lstBefore, objSeen.lstBanned = objSeen.lstBanned, lstNow
    if objGlance.blnLearn:
        return
    setNow = {strId.casefold() for strId in lstNow}
    lstGone = [
        strId for strId in lstBefore if strId.casefold() not in setNow and not objGlance.objNotes.took_away(f"ban:{strId}")
    ]
    if len(lstGone) > _MANY:
        strWords = "These players can come back. Look through the list of bans."
        yield Doubt(f"{BANS}:many", f"{count(len(lstGone), 'ban')} were lifted outside this app", strWords, "players")
        return
    for strId in lstGone:
        yield Doubt(
            f"{BANS}:{strId}",
            f"The ban of {strId} was lifted outside this app",
            "An admin can do that in the game. If nobody did, ban the player again.",
            "players",
        )


# The world


def world(objGlance: Glance) -> Iterator[Doubt]:
    """The world the server loads: another one, a save that is gone, broken or far smaller, and what does not belong."""
    objEngine, objSeen = objGlance.objEngine, objGlance.objSeen
    objLayout = objEngine.objLayout
    if objLayout is None:
        return
    strNow = saves.active_world(objLayout)
    if strNow.casefold() != objSeen.strWorld.casefold():
        strBefore, objSeen.strWorld = objSeen.strWorld, strNow
        objSeen.intLevel, objSeen.lstPlayers = 0, []
        if strBefore and not objGlance.blnLearn:
            strWords = f"It was {strBefore} and is {strNow or 'none'} now. Your players begin again there. The old world is not deleted."
            yield Doubt(f"{WORLD}:other", "The server loads another world now", strWords, "backups")
    if not strNow:
        return
    pthWorld = objLayout.worlds / strNow
    pthLevel = pthWorld / "Level.sav"
    try:
        intLevel = pthLevel.stat().st_size
    except FileNotFoundError:
        # A world that was never saved has nothing to lose.
        if objSeen.intLevel and not objGlance.blnLearn:
            strWords = "Its main file is not there. Stop the server and go back to a backup before it begins an empty world."
            yield Doubt(f"{WORLD}:gone", "The world's save is gone", strWords, "backups")
        elif objGlance.blnLearn:
            objSeen.intLevel, objSeen.lstPlayers = 0, []
        return
    if not begins_well(pthLevel):
        strWords = "Its main file does not begin like a save. World tools can check it and put it right."
        if f"{WORLD}:broken" not in objSeen.lstFine:
            yield Doubt(f"{WORLD}:broken", "The world's save looks damaged", strWords, "worldtools")
    elif not objGlance.blnLearn and intLevel * 2 < objSeen.intLevel:
        strWords = "It has less than half its size. A lot is missing, or somebody put another world in its place."
        yield Doubt(f"{WORLD}:small", "The world became much smaller", strWords, "worldtools")
    else:
        objSeen.intLevel = intLevel
    yield from _players(objGlance, pthWorld)
    for strFile, strWhy in clean.strangers(pthWorld):
        if f"{WORLD}:stranger/{strFile}" not in objSeen.lstFine:
            yield Doubt(f"{WORLD}:stranger/{strFile}", f"{strFile} does not belong in the world", strWhy, "worldtools")


def _players(objGlance: Glance, pthWorld: Path) -> Iterator[Doubt]:
    """Characters whose files are gone. The game never deletes any."""
    objSeen = objGlance.objSeen
    try:
        lstNow = sorted(pthFile.stem.upper() for pthFile in (pthWorld / "Players").iterdir() if pthFile.suffix == ".sav")
    except FileNotFoundError:
        lstNow = []
    lstGone = [strId for strId in objSeen.lstPlayers if strId not in lstNow]
    if lstGone and not objGlance.blnLearn:
        # Until somebody says that it is fine, the old list stays, so that a second look sees it too.
        intPeople = sum(not strId.endswith("_DPS") for strId in lstGone) or 1
        strWords = "These players would begin again. Their files are in the backups, and World tools can bring them back."
        yield Doubt(
            f"{WORLD}:players", f"{count(intPeople, 'character')} disappeared from the world", strWords, "worldtools"
        )
        return
    objSeen.lstPlayers = lstNow


# Backups


def _same_time(intOne: int, intOther: int) -> bool:
    """Says if two times of a file are the same, apart from whole hours and what a drive rounds."""
    intApart = abs(intOne - intOther) % _HOUR
    return min(intApart, _HOUR - intApart) <= _SLACK


def backups(objGlance: Glance) -> Iterator[Doubt]:
    """Backups that somebody else deleted or changed. A folder on a drive that is away is not looked at."""
    objEngine, objSeen = objGlance.objEngine, objGlance.objSeen
    lstFolders = [objEngine.backup_folder]
    if strOther := objEngine.settings.objBackup.strCopyTo.strip():
        lstFolders.append(Path(strOther))
    dicNow: dict[str, list[int]] = {}
    lstGone: list[str] = []
    lstChanged: list[str] = []
    for pthFolder in dict.fromkeys(lstFolders):
        dicOld = {strFile: lstMark for strFile, lstMark in objSeen.dicBackups.items() if Path(strFile).parent == pthFolder}
        if not pthFolder.is_dir():
            dicNow |= dicOld
            continue
        for pthFile in pthFolder.glob("*.zip"):
            objDetails = pthFile.stat()
            dicNow[str(pthFile)] = [objDetails.st_size, objDetails.st_mtime_ns]
        for strFile, (intSize, intTime) in dicOld.items():
            if strFile not in dicNow:
                if not objGlance.objNotes.took_away(strFile):
                    lstGone.append(strFile)
            elif dicNow[strFile][0] != intSize or not _same_time(dicNow[strFile][1], intTime):
                lstChanged.append(strFile)
    objSeen.dicBackups = dicNow
    if objGlance.blnLearn:
        return
    if lstGone:
        strWords = f"{Path(lstGone[0]).name} is one of them. Somebody who wants to harm you deletes these first."
        if len(lstGone) == 1:
            strWords = f"It was {Path(lstGone[0]).name}. This app did not delete it."
        yield Doubt(f"{BACKUPS}:gone", f"{count(len(lstGone), 'backup')} disappeared", strWords, "backups")
    if lstChanged:
        strWords = f"{Path(lstChanged[0]).name} is not what this app wrote. Do not go back to it before you checked it."
        yield Doubt(f"{BACKUPS}:changed", f"{count(len(lstChanged), 'backup')} changed afterwards", strWords, "backups")


# This app's own files


def _print(pthFile: Path) -> str:
    """The fingerprint of a small file, or nothing when it is not there."""
    try:
        return hashlib.sha256(pthFile.read_bytes()).hexdigest()
    except FileNotFoundError:
        return ""


def own(objGlance: Glance) -> Iterator[Doubt]:
    """The app's own files with rights, passwords and choices, when somebody else wrote them."""
    objSeen, pthRoot = objGlance.objSeen, objGlance.objEngine.objPaths.pthRoot
    for strFile in ownwork.OWN:
        strNow, strBefore = _print(pthRoot / strFile), objSeen.dicOwn.get(strFile, "")
        if strNow != strBefore and strNow != objGlance.objNotes.written(strFile):
            # The app may be writing it at this moment. Its note follows at once.
            strNow = _print(pthRoot / strFile)
            strWritten = ownwork.Notes(pthRoot).written(strFile)
            if strBefore and strNow != strWritten and not objGlance.blnLearn:
                strWhat, strWords, strPage = _OWN_WORDS[strFile]
                strTitle = f"{strWhat} were changed outside this app" if strNow else f"{strWhat} are gone"
                if strWhat.startswith("The list"):
                    strTitle = f"{strWhat} was changed outside this app" if strNow else f"{strWhat} is gone"
                yield Doubt(f"{OWN}:{strFile}", strTitle, strWords, strPage)
        objSeen.dicOwn[strFile] = strNow


def plugins(objGlance: Glance) -> Iterator[Doubt]:
    """The plug-ins of the control panel, one fingerprint for each folder."""
    objSeen, pthFolder = objGlance.objSeen, objGlance.objEngine.objPaths.pthRoot / "site" / "plug-ins"
    dicNow: dict[str, str] = {}
    for pthPlugin in sorted(pthFolder.iterdir()) if pthFolder.is_dir() else []:
        if pthPlugin.is_dir() and not pthPlugin.name.startswith("."):
            objHash = hashlib.sha256()
            for pthFile in sorted(pthPlugin.rglob("*")):
                if pthFile.is_file() and not pthFile.is_symlink():
                    objHash.update(f"{pthFile.relative_to(pthPlugin).as_posix()}\0{_print(pthFile)}\0".encode())
            dicNow[pthPlugin.name] = objHash.hexdigest()
    dicBefore, objSeen.dicPlugins = objSeen.dicPlugins, dicNow
    if objGlance.blnLearn:
        return
    for strName, strPrint in dicNow.items():
        if dicBefore.get(strName) != strPrint:
            strWords = "People who sign in on the control panel open its pages. If you did not do this, remove it."
            strTitle = f"The plug-in {strName} was changed outside this app"
            if strName not in dicBefore:
                strTitle = f"The plug-in {strName} was not added by this app"
            yield Doubt(f"{PLUGINS}:{strName}", strTitle, strWords, "remote:own")


LOOKS: dict[str, Callable[[Glance], Iterator[Doubt]]] = {
    SETTINGS: settings,
    BANS: bans,
    WORLD: world,
    BACKUPS: backups,
    OWN: own,
    PLUGINS: plugins,
}
