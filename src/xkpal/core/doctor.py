"""Finds what is wrong with a server's settings files, and puts it right.

The server says nothing when it cannot use a setting: it falls back to its own value and later writes that
over the file. Most reports of settings that "do not work" come down to the things checked here.
"""

from __future__ import annotations

import contextlib
import difflib
import re
import stat
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from . import catalog, ini, saves, tuning
from .catalog import Setting, Type
from .layout import ServerLayout
from .process import split_arguments
from .settings import LaunchSettings
from .text import count
from .tuning import EngineConfig
from .worldconfig import WorldConfig

THREADING = ("-useperfthreads", "-noasyncloadingthread", "-usemultithreadfords")
# Names that guides and old generators still hand out.
RENAMED = {
    "busedefenseotherguildplayer": "bEnableDefenseOtherGuildPlayer",
    "bdeathpenalty": "DeathPenalty",
}
_YES, _NO = {"1", "yes", "on"}, {"0", "no", "off"}


@dataclass(frozen=True, slots=True)
class Finding:
    """One thing the check found, with everything needed to fix it."""

    strId: str
    strTitle: str
    strText: str
    # A judgement call, so it is offered and never picked for the user.
    blnAdvice: bool = False
    dicChanges: Mapping[str, str] = field(default_factory=dict)
    tupDrop: tuple[str, ...] = ()
    dicSpeed: Mapping[str, object] = field(default_factory=dict)
    dicStart: Mapping[str, object] = field(default_factory=dict)
    # A world whose own settings win over the file.
    pthWorld: Path | None = None
    tupLocked: tuple[Path, ...] = ()


def check(
    objLayout: ServerLayout, objWorld: WorldConfig, objEngine: EngineConfig, objLaunch: LaunchSettings
) -> list[Finding]:
    """What is wrong now, counting changes that already wait for the next start as made."""
    dicDefaults = objWorld.defaults()
    objFound = ini.Rescue(dict(objWorld.dicWaiting)) if objWorld.blnWhole else objWorld.found()
    dicValues = {**objFound.dicValues, **objWorld.dicWaiting}
    lstResult: list[Finding] = []
    if objFound.lstDamage:
        lstResult.append(
            Finding(
                "damage",
                "The settings line is damaged",
                f"The server cannot read it, so it would use its own values instead: {'; '.join(objFound.lstDamage)}. "
                f"{count(len(objFound.dicValues), 'setting')} could still be read and will be kept.",
            )
        )
    lstResult += _elsewhere(objLayout, dicValues)
    lstNames, dicRenamed = _names(dicValues, dicDefaults)
    lstResult += lstNames
    lstResult += _repeated(objFound)
    lstResult += _unusable({**dicValues, **dicRenamed})
    lstResult += _missing(dicValues, dicRenamed, dicDefaults)
    lstResult += _clashes(dicValues, dicDefaults, objLaunch)
    lstResult += _locked(objLayout, objEngine)
    strActive = saves.active_world(objLayout)
    if saves.valid_id(strActive) and objWorld.world_overrides(pthFolder := objLayout.worlds / strActive):
        lstResult.append(
            Finding(
                "world",
                "The world carries its own settings",
                "It came from co-op with a WorldOption.sav file, which wins over World settings. "
                "Fixing this sets the file aside. A running server is restarted.",
                pthWorld=pthFolder,
            )
        )
    lstResult += _speed(objEngine, objLaunch)
    return lstResult


def fix(
    lstFindings: Sequence[Finding],
    objWorld: WorldConfig,
    objEngine: EngineConfig,
    objLaunch: LaunchSettings,
    *,
    blnNow: bool,
) -> None:
    """Fixes what was found. Nothing outside the given list is touched."""
    for objItem in lstFindings:
        for pthLocation in objItem.tupLocked:
            with contextlib.suppress(OSError):
                pthLocation.chmod(pthLocation.stat().st_mode | stat.S_IWUSR)
        for strName, varValue in objItem.dicStart.items():
            setattr(objLaunch, strName, varValue)
    if any(objItem.strId == "damage" or objItem.dicChanges or objItem.tupDrop for objItem in lstFindings):
        dicValues = {**({} if objWorld.blnWhole else objWorld.found().dicValues), **objWorld.dicWaiting}
        for objItem in lstFindings:
            for strKey in objItem.tupDrop:
                dicValues.pop(strKey, None)
        for objItem in lstFindings:
            if objItem.strId != "missing":
                dicValues |= objItem.dicChanges
        # Last, and only what nothing else brought in.
        for objItem in lstFindings:
            if objItem.strId == "missing":
                dicValues = {**objItem.dicChanges, **dicValues}
        objWorld.replace_all(dicValues, blnNow=blnNow)
    dicSpeed = {strName: varValue for objItem in lstFindings for strName, varValue in objItem.dicSpeed.items()}
    if dicSpeed:
        (objEngine.write if blnNow else objEngine.hold)(dicSpeed)


def filled(strText: str, dicNames: Mapping[str, str]) -> dict[str, str]:
    """Settings from any text someone copied: a whole file, one line, or a few lines. Only usable values."""
    dicValues = ini.understand(strText, {*catalog.BY_KEY, *dicNames}).dicValues
    _, dicRenamed = _names(dicValues, dicNames)
    dicValues |= dicRenamed
    for objItem in _unusable(dicValues):
        dicValues |= objItem.dicChanges
    dicResult = {}
    for strKey, strRaw in dicValues.items():
        objSetting = catalog.BY_KEY.get(strKey)
        if objSetting is not None:
            with contextlib.suppress(catalog.SettingError):
                dicResult[strKey] = catalog.to_raw(objSetting, catalog.to_python(objSetting, strRaw))
        elif strKey in dicNames:
            dicResult[strKey] = strRaw
    return dicResult


def _elsewhere(objLayout: ServerLayout, dicValues: Mapping[str, str]) -> list[Finding]:
    """Settings typed into a file the server does not use."""
    lstResult = []
    with contextlib.suppress(OSError):
        strText, _ = ini.read_text(objLayout.default_world_settings)
        dicEdited = ini.understand(strText, catalog.BY_KEY).dicValues
        tupMarks = ("ServerName", "ServerDescription", "ServerPassword", "AdminPassword")
        if any(strKey in dicEdited and not _plain(strKey, dicEdited[strKey]) for strKey in tupMarks):
            dicChanges = _brought(dicEdited, dicValues)
            if dicChanges:
                lstResult.append(
                    Finding(
                        "example",
                        "Settings were typed into the example file",
                        "DefaultPalWorldSettings.ini is only an example that the server never reads. "
                        f"Fixing this copies {count(len(dicChanges), 'setting')} to the real file.",
                        dicChanges=dicChanges,
                    )
                )
    strOther = "Linux" if objLayout.blnWindows else "Windows"
    pthLocation = objLayout.saved / "Config" / f"{strOther}Server" / "PalWorldSettings.ini"
    if not dicValues:
        with contextlib.suppress(OSError):
            strText, _ = ini.read_text(pthLocation)
            dicChanges = _brought(ini.understand(strText, catalog.BY_KEY).dicValues, dicValues)
            if dicChanges:
                lstResult.append(
                    Finding(
                        "system",
                        f"Your settings are in the folder for {strOther}",
                        f"This server reads a different folder, so {count(len(dicChanges), 'setting')} "
                        "had no effect. Fixing this copies them over.",
                        dicChanges=dicChanges,
                    )
                )
    return lstResult


def _plain(strKey: str, strRaw: str) -> bool:
    """Says if a value is just the game's own default."""
    objSetting = catalog.BY_KEY.get(strKey)
    return objSetting is not None and catalog.same(objSetting, strRaw, objSetting.strDefault)


def _brought(dicSource: Mapping[str, str], dicValues: Mapping[str, str]) -> dict[str, str]:
    """What differs from the server's own values in one file and was never set in the other."""
    return {
        strKey: strRaw
        for strKey, strRaw in dicSource.items()
        if strKey in catalog.BY_KEY
        and not _plain(strKey, strRaw)
        and (strKey not in dicValues or _plain(strKey, dicValues[strKey]))
    }


def _names(dicValues: Mapping[str, str], dicDefaults: Mapping[str, str]) -> tuple[list[Finding], dict[str, str]]:
    """Finds setting names that are misspelled, renamed or unknown."""
    dicKnown = {strName.lower(): strName for strName in (*catalog.BY_KEY, *dicDefaults)}
    lstResult: list[Finding] = []
    dicRenamed: dict[str, str] = {}
    for strKey, strRaw in dicValues.items():
        if strKey in catalog.BY_KEY or strKey in dicDefaults:
            continue
        strRight = dicKnown.get(strKey.lower())
        if strRight is not None:
            strTitle, strWords = (
                f"{strKey} should be written {strRight}",
                "Capital letters matter to some tools that read this file.",
            )
        else:
            strRight = RENAMED.get(strKey.lower())
            if strRight is None:
                lstClose = difflib.get_close_matches(strKey.lower(), dicKnown, 1, 0.86)
                strRight = dicKnown[lstClose[0]] if lstClose else None
            strTitle = f"{strKey} is not a setting"
            strWords = f"It looks like {strRight} was meant, so the server ignores it."
        if strRight is None:
            # Without the example file of the installed version, it may just be newer than this app.
            if dicDefaults:
                strWords = "The server does not have it, so it does nothing. Fixing this takes it out."
                lstResult.append(Finding(f"name:{strKey}", strTitle, strWords, blnAdvice=True, tupDrop=(strKey,)))
            continue
        dicChanges = {}
        if strRight not in dicValues or _plain(strRight, dicValues[strRight]):
            dicChanges[strRight] = dicRenamed[strRight] = strRaw
        lstResult.append(Finding(f"name:{strKey}", strTitle, strWords, dicChanges=dicChanges, tupDrop=(strKey,)))
    return lstResult, dicRenamed


def _repeated(objFound: ini.Rescue) -> list[Finding]:
    """Finds settings that are in the file more than once."""
    lstResult = []
    for strKey, lstAllValues in objFound.dicRepeated.items():
        if strKey in catalog.SECRET_KEYS or len(set(lstAllValues)) == 1:
            strWords = "The last one is kept."
        else:
            strWords = f"The values are {', '.join(lstAllValues)}. The last one is kept."
        strTitle = f"{strKey} is in the file {len(lstAllValues)} times"
        lstResult.append(Finding(f"twice:{strKey}", strTitle, strWords, dicChanges={strKey: lstAllValues[-1]}))
    return lstResult


def _number(strRaw: str) -> float | None:
    """The number someone meant by ``2x``, ``1,5`` or ``150%``."""
    mchFound = re.fullmatch(r"\s*([+-]?\d+(?:[.,]\d+)?|[+-]?[.,]\d+)\s*(%|[a-z]*)\s*", strRaw, re.IGNORECASE)
    if mchFound is None:
        return None
    dblNumber = float(mchFound[1].replace(",", "."))
    return dblNumber / 100 if mchFound[2] == "%" else dblNumber


def _unusable(dicValues: Mapping[str, str]) -> list[Finding]:
    """Finds values the server cannot use."""
    lstResult = []
    for strKey, strRaw in dicValues.items():
        objSetting = catalog.BY_KEY.get(strKey)
        if objSetting is None:
            continue
        tupProblem = _value(objSetting, strRaw)
        if tupProblem is not None:
            strWords, strNew, blnAdvice = tupProblem
            lstResult.append(
                Finding(
                    f"value:{strKey}",
                    f"{objSetting.strLabel}: {strWords}",
                    _say(objSetting, strNew),
                    blnAdvice,
                    {strKey: strNew},
                )
            )
    return lstResult


def _say(objSetting: Setting, strRaw: str) -> str:
    """Says in words what a fix will do, without ever showing a password."""
    if objSetting.enmType is Type.SECRET:
        return "Fixing this keeps the password and writes it the way the server reads it."
    varValue = catalog.to_python(objSetting, strRaw)
    if isinstance(varValue, bool):
        return f"Fixing this makes it {'on' if varValue else 'off'}."
    if isinstance(varValue, list):
        return f"Fixing this makes it {', '.join(varValue) or 'empty'}."
    if isinstance(varValue, float):
        return f"Fixing this makes it {varValue:g}."
    return f"Fixing this makes it {dict(objSetting.tupChoices).get(str(varValue), varValue) or 'empty'}."


def _value(objSetting: Setting, strRaw: str) -> tuple[str, str, bool] | None:
    """What is wrong with one value, what it should be, and whether that is only a guess."""
    strRaw = strRaw.strip()
    strInside = ini.unquote(strRaw).strip()
    blnQuoted = strRaw.startswith('"')
    match objSetting.enmType:
        case Type.INT | Type.RATE:
            dblNumber = _number(strInside)
            if dblNumber is None:
                return f"{strRaw[:40] or 'nothing'} is not a number", objSetting.strDefault, False
            dblLow, dblHigh = objSetting.dblMinimum, objSetting.dblMaximum
            if dblLow is not None and dblNumber < dblLow:
                return f"{dblNumber:g} is below the lowest allowed, {dblLow:g}", catalog.to_raw(objSetting, dblLow), False
            if dblHigh is not None and dblNumber > dblHigh:
                return f"{dblNumber:g} is above the highest allowed, {dblHigh:g}", catalog.to_raw(objSetting, dblHigh), False
            if blnQuoted or not re.fullmatch(r"[+-]?(\d+\.?\d*|\.\d+)", strRaw):
                return "the number is not written the way the server reads it", catalog.to_raw(objSetting, dblNumber), False
        case Type.BOOL:
            strWord = strInside.lower()
            if strWord in ("true", "false") and not blnQuoted:
                return None
            if strWord in _YES | _NO | {"true", "false"}:
                return f"{strRaw} should be True or False", str(strWord in _YES or strWord == "true"), False
            return f"{strRaw[:40] or 'nothing'} is neither True nor False", objSetting.strDefault, False
        case Type.CHOICE:
            dicNames = {strName.lower(): strName for strName, _ in objSetting.tupChoices}
            if strInside.lower() in dicNames:
                return ("it should not be in quotation marks", dicNames[strInside.lower()], False) if blnQuoted else None
            lstClose = difflib.get_close_matches(strInside.lower(), dicNames, 1, 0.75)
            strNew = dicNames[lstClose[0]] if lstClose else objSetting.strDefault
            return f"{strInside[:40] or 'nothing'} is not one of the choices", strNew, bool(strInside) and not lstClose
        case Type.PLATFORMS | Type.LIST:
            varValue = catalog.to_python(objSetting, strRaw)
            assert isinstance(varValue, list)
            if objSetting.enmType is Type.PLATFORMS and not varValue:
                return "nobody is allowed to join", objSetting.strDefault, False
            if varValue and not strRaw.startswith("("):
                return "the brackets are missing", catalog.to_raw(objSetting, varValue), False
        case _:
            if len(strRaw) < 2 or not (blnQuoted and strRaw.endswith('"')):
                return "text has to be in quotation marks", ini.quote(strInside.replace('"', "").replace("\n", " ")), False
    return None


def _missing(dicValues: Mapping[str, str], dicRenamed: Mapping[str, str], dicDefaults: Mapping[str, str]) -> list[Finding]:
    """Finds settings that are not in the file, and platforms that are shut out."""
    lstResult = []
    dicWanted = dicDefaults or {objSetting.strKey: objSetting.strDefault for objSetting in catalog.SETTINGS}
    # An example file that lists only a few settings is not a list of all of them.
    dicChanges = {
        strKey: catalog.BY_KEY[strKey].strDefault if strKey in catalog.BY_KEY else strRaw
        for strKey, strRaw in dicWanted.items()
        if strKey not in dicValues and strKey not in dicRenamed
    }
    if dicChanges:
        strTitle = f"{count(len(dicChanges), 'setting is', 'settings are')} missing from the file"
        lstResult.append(
            Finding(
                "missing",
                strTitle if dicValues else "The settings file is empty",
                "The server uses its own values for them. Fixing this writes those values in, so nothing is left out.",
                dicChanges=dicChanges,
            )
        )
    varOffered, varAllowed = (
        catalog.to_python(catalog.BY_KEY["CrossplayPlatforms"], dicSource.get("CrossplayPlatforms", ""))
        for dicSource in (dicDefaults, dicValues)
    )
    assert isinstance(varOffered, list) and isinstance(varAllowed, list)
    lstLeftOut = [strName for strName in varOffered if strName not in varAllowed]
    if varAllowed and lstLeftOut:
        lstResult.append(
            Finding(
                "platforms",
                f"Players on {' and '.join(lstLeftOut)} cannot join",
                "The installed version of the server allows them, but this file does not. Files from before an update "
                "often leave out a new platform.",
                blnAdvice=True,
                dicChanges={
                    "CrossplayPlatforms": catalog.to_raw(catalog.BY_KEY["CrossplayPlatforms"], [*varAllowed, *lstLeftOut])
                },
            )
        )
    return lstResult


def _clashes(dicValues: Mapping[str, str], dicDefaults: Mapping[str, str], objLaunch: LaunchSettings) -> list[Finding]:
    """Finds settings that get in each other's way."""
    lstResult = []

    def on(strKey: str) -> bool:
        """Says if a setting is on in this file."""
        return dicValues.get(strKey, "").strip().lower() == "true"

    def port(strKey: str) -> int:
        """The port number of a setting in this file."""
        return int(catalog.to_python(catalog.BY_KEY[strKey], dicValues.get(strKey, "")))  # type: ignore[arg-type]

    if on("RESTAPIEnabled") and on("RCONEnabled") and port("RESTAPIPort") == port("RCONPort"):
        strRcon = "25575" if port("RESTAPIPort") != 25575 else "25576"
        lstResult.append(
            Finding(
                "ports",
                f"The REST API and RCON both use port {port('RCONPort')}",
                f"Only one of them can. Fixing this moves RCON to {strRcon}.",
                dicChanges={"RCONPort": strRcon},
            )
        )
    if (strLevel := dicValues.get("Difficulty", "None")).lower() in ("casual", "normal", "hard"):
        lstResult.append(
            Finding(
                "difficulty",
                f"Difficulty is set to {strLevel}",
                "Guides disagree on whether this replaces your own rates on a server. Custom is the safe choice.",
                blnAdvice=True,
                dicChanges={"Difficulty": "None"},
            )
        )
    return lstResult


def _locked(objLayout: ServerLayout, objEngine: EngineConfig) -> list[Finding]:
    """Finds settings files that are marked as read-only."""
    lstLocked = []
    for pthLocation in (objLayout.world_settings, objEngine.pthLocation):
        with contextlib.suppress(OSError):
            if not pthLocation.stat().st_mode & stat.S_IWUSR:
                lstLocked.append(pthLocation)
    if not lstLocked:
        return []
    return [
        Finding(
            "locked",
            f"{' and '.join(pthLocation.name for pthLocation in lstLocked)} cannot be changed",
            "Marked as read-only, often to stop the server from writing over it. This app applies changes while the "
            "server is closed, so that is not needed.",
            tupLocked=tuple(lstLocked),
        )
    ]


def _speed(objEngine: EngineConfig, objLaunch: LaunchSettings) -> list[Finding]:
    """Finds a tick rate or a start option that makes the server slower."""
    lstResult = []
    intLost = tuning.misplaced(objEngine.text())
    objWanted = objEngine.wanted()
    if intLost and not objEngine.dicWaiting:
        intRate = (
            intLost if tuning.LOWEST <= intLost <= tuning.HIGHEST and not objWanted.intTickRate else objWanted.intTickRate
        )
        lstResult.append(
            Finding(
                "place",
                "The tick rate is in the wrong place",
                f"Engine.ini has {intLost} under a heading where the server never looks. Fixing this moves it.",
                dicSpeed={"intTickRate": intRate},
            )
        )
    if objWanted.intTickRate > tuning.HIGHEST:
        strWords = "The server cannot keep that up. Fixing this goes back to its own 60."
        lstResult.append(Finding("rate", f"The tick rate is {objWanted.intTickRate}", strWords, dicSpeed={"intTickRate": 0}))
    elif 0 < objWanted.intTickRate < tuning.NORMAL:
        lstResult.append(
            Finding(
                "rate",
                f"The server is held to {objWanted.intTickRate} ticks a second",
                "Its own speed is 60. A lower one saves processor time but makes fights and movement less smooth.",
                blnAdvice=True,
                dicSpeed={"intTickRate": 0},
            )
        )
    with contextlib.suppress(Exception):
        lstTyped = split_arguments(objLaunch.strExtra)
        lstKept = [strWord for strWord in lstTyped if strWord.lower() not in THREADING]
        if objLaunch.blnPerformanceFlags or len(lstKept) != len(lstTyped):
            dicStart: dict[str, object] = {"blnPerformanceFlags": False}
            if len(lstKept) != len(lstTyped):
                dicStart["strExtra"] = _join(lstKept)
            lstResult.append(
                Finding(
                    "threads",
                    "The multithreading options are on",
                    "They helped older versions. Since 1.0, Pocketpair says leaving them out may run better.",
                    blnAdvice=True,
                    dicStart=dicStart,
                )
            )
        lstRest = [strWord for strWord in lstTyped if not strWord.lower().startswith("-port=")]
        if len(lstRest) != len(lstTyped):
            lstResult.append(
                Finding(
                    "port",
                    "The game port is set twice",
                    f"Server setup says {objLaunch.intPort}, and the extra start options have their own. "
                    "Fixing this keeps the one in Server setup.",
                    dicStart={"strExtra": _join(lstRest)},
                )
            )
    return lstResult


def _join(lstWords: Sequence[str]) -> str:
    """Joins words into one line again, with quotes where they are needed."""
    return " ".join(f'"{strWord}"' if " " in strWord else strWord for strWord in lstWords)
