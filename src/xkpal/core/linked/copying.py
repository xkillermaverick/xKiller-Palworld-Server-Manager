"""Takes the world settings, the speed and the mods of one server over to others."""

from __future__ import annotations

import hashlib
from collections.abc import Collection
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path
from typing import Any

from .. import text
from .code import LinkError
from .line import Line

# What makes a server this one and no other. It is never copied. Passwords and ports do not even come along.
OWN = frozenset({"ServerName", "ServerDescription", "Region", "ServerPlayerMaxNum", "LogFormatType"})
MODS = "/api/link/mods"
SPEED = "/api/link/speed"


class Part(StrEnum):
    """What can be copied."""

    WORLD = "world"
    SPEED = "speed"
    MODS = "mods"


# The right that each part takes, on both sides.
RIGHTS = {Part.WORLD: "settings", Part.SPEED: "settings", Part.MODS: "mods"}


@dataclass(frozen=True, slots=True)
class Difference:
    """One thing that is not the same."""

    strKey: str
    strLabel: str
    varHere: Any  # What the server has that is copied from.
    varThere: Any


@dataclass(frozen=True, slots=True)
class _Step:
    """One mod that has to be brought there, or only turned on or off."""

    objDifference: Difference
    dicHere: dict[str, Any]
    strThere: str = ""  # Its mark on the other server, when it is there.
    blnBring: bool = True


# The world


async def _settings(objLine: Line) -> dict[str, dict[str, Any]]:
    """Every world setting of a server that can be changed from outside."""
    dicSaid = await objLine.call("GET", "/api/settings")
    return {
        str(dicOne["key"]): dicOne
        for dicGroup in dicSaid.get("groups", [])
        for dicOne in dicGroup.get("settings", [])
        if dicOne["key"] not in OWN
    }


async def _world(objFrom: Line, objTo: Line) -> list[Difference]:
    """A setting that only one of them knows is left out, because the versions may differ."""
    dicFrom, dicTo = await _settings(objFrom), await _settings(objTo)
    return [
        Difference(strKey, str(dicOne.get("label") or strKey), dicOne["value"], dicTo[strKey]["value"])
        for strKey, dicOne in dicFrom.items()
        if strKey in dicTo and dicOne["value"] != dicTo[strKey]["value"]
    ]


# The speed


async def _speed(objFrom: Line, objTo: Line) -> list[Difference]:
    """The two settings of the engine."""
    dicFrom, dicTo = await objFrom.call("GET", SPEED), await objTo.call("GET", SPEED)
    lstAll = [
        Difference("rate", "Ticks each second", dicFrom["rate"] or "Normal", dicTo["rate"] or "Normal"),
        Difference("data", "More data per player", dicFrom["data"], dicTo["data"]),
    ]
    return [objOne for objOne in lstAll if objOne.varHere != objOne.varThere]


# The mods


def _step(dicHere: dict[str, Any], lstThere: list[dict[str, Any]]) -> _Step | None:
    """What has to be done for one mod, or nothing when it is the same or cannot be compared."""
    strKey, strName, strVersion = str(dicHere["id"]), str(dicHere["name"]), str(dicHere["version"])
    if not lstThere:
        return _Step(Difference(strKey, strName, strVersion or "Installed", "Missing"), dicHere)
    dicThere = lstThere[0]
    # There it came together with other mods, and those would go with the old version.
    if len(lstThere) > 1 or not set(dicThere["parts"]) <= set(dicHere["parts"]):
        return None
    strOther, strId = str(dicThere["version"]), str(dicThere["id"])
    if strVersion != strOther if strVersion and strOther else dicHere["size"] != dicThere["size"]:
        objDifference = Difference(strKey, strName, strVersion or "This version", strOther or "Another version")
        return _Step(objDifference, dicHere, strId)
    if dicHere["on"] != dicThere["on"]:
        return _Step(Difference(strKey, strName, dicHere["on"], dicThere["on"]), dicHere, strId, blnBring=False)
    return None


async def _steps(objFrom: Line, objTo: Line) -> tuple[bool, list[_Step]]:
    """If Workshop mods have to be allowed there, and what has to be done for the mods. Other mods stay as they are."""
    dicFrom, dicTo = await objFrom.call("GET", MODS), await objTo.call("GET", MODS)
    lstSteps = []
    for dicHere in dicFrom["mods"]:
        setParts = set(dicHere["parts"])
        objStep = _step(dicHere, [dicThere for dicThere in dicTo["mods"] if setParts & set(dicThere["parts"])])
        if objStep is not None:
            lstSteps.append(objStep)
    return bool(dicFrom["allowed"] and not dicTo["allowed"]), lstSteps


async def _mods(objFrom: Line, objTo: Line) -> list[Difference]:
    """Mods that are missing there, of another version, or turned off here and on there."""
    blnAllow, lstSteps = await _steps(objFrom, objTo)
    lstFirst = [Difference("", "Load Workshop mods", True, False)] if blnAllow else []
    return [*lstFirst, *(objStep.objDifference for objStep in lstSteps)]


async def _bring(objFrom: Line, objTo: Line, objStep: _Step, pthFolder: Path) -> None:
    """Takes one mod over. The file is kept until the last server has it."""
    dicHere = objStep.dicHere
    strId, strName = str(dicHere["id"]), str(dicHere["name"])
    if objStep.blnBring:
        pthFile = pthFolder / f"{hashlib.sha256(strId.encode()).hexdigest()[:20]}.zip"
        if not pthFile.is_file():
            pthPart = pthFile.with_suffix(".part")
            await objFrom.take(f"{MODS}/file", {"id": strId}, pthPart)
            pthPart.rename(pthFile)
        dicWith = {"name": f"{strName.replace('/', ' ').replace(chr(92), ' ')}.zip", "version": str(dicHere["version"])}
        await objTo.give("/api/mods/upload", {**dicHere["origin"], **dicWith, "replaces": objStep.strThere}, pthFile)
    # A mod that was just added is on, so this is asked again.
    for dicThere in (await objTo.call("GET", MODS))["mods"]:
        if set(dicHere["parts"]) & set(dicThere["parts"]) and dicThere["on"] != dicHere["on"]:
            await objTo.call("POST", MODS, {"id": dicThere["id"], "on": dicHere["on"]})


async def _copy_mods(objFrom: Line, objTo: Line, pthFolder: Path) -> str:
    """Takes over what is different. One mod that fails does not keep the others from getting there."""
    blnAllow, lstSteps = await _steps(objFrom, objTo)
    if blnAllow:
        await objTo.call("POST", "/api/mods/switch", {"on": True})
    lstProblems = []
    for objStep in lstSteps:
        try:
            await _bring(objFrom, objTo, objStep, pthFolder)
        except LinkError as excError:
            lstProblems.append(f"{objStep.dicHere['name']}: {excError}")
    intDone = len(lstSteps) - len(lstProblems) + blnAllow
    lstSaid = [f"{text.count(intDone, 'mod')} changed. It counts after the next restart."] if intDone else []
    return " ".join([*lstSaid, *lstProblems])


# All of it


def allowed(objFrom: Line, objTo: Line, setParts: Collection[Part]) -> list[Part]:
    """What of it may be read here and changed there."""
    return [
        enmPart for enmPart in Part if enmPart in setParts and objFrom.may(RIGHTS[enmPart]) and objTo.may(RIGHTS[enmPart])
    ]


async def differences(objFrom: Line, objTo: Line, setParts: Collection[Part] = (Part.WORLD,)) -> list[Difference]:
    """What would change."""
    dicLook = {Part.WORLD: _world, Part.SPEED: _speed, Part.MODS: _mods}
    return [objOne for enmPart in allowed(objFrom, objTo, setParts) for objOne in await dicLook[enmPart](objFrom, objTo)]


async def copy(objFrom: Line, objTo: Line, setParts: Collection[Part], pthFolder: Path) -> str:
    """Copies what is different, and says what happened. Mods wait in the folder on their way."""
    lstParts = allowed(objFrom, objTo, setParts)
    if not lstParts:
        raise LinkError("This manager was not given the right to change that there.")
    lstSaid = []
    for enmPart, fncLook, strPath in ((Part.WORLD, _world, "/api/settings"), (Part.SPEED, _speed, SPEED)):
        if enmPart in lstParts and (lstFound := await fncLook(objFrom, objTo)):
            dicValues = {objOne.strKey: objOne.varHere for objOne in lstFound}
            if enmPart is Part.SPEED:
                dicValues = {strKey: 0 if varValue == "Normal" else varValue for strKey, varValue in dicValues.items()}
            dicWith = {"values": dicValues} if enmPart is Part.WORLD else dicValues
            dicSaid = await objTo.call("POST", strPath, dicWith)
            lstSaid.append(f"{text.count(len(lstFound), 'setting')} changed. {dicSaid.get('said', '')}".strip())
    if Part.MODS in lstParts and (strSaid := await _copy_mods(objFrom, objTo, pthFolder)):
        lstSaid.append(strSaid)
    return " ".join(lstSaid) or "It was the same already."
