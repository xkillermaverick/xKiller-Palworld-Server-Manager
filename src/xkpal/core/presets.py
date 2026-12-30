"""Ready-made and saved sets of world settings."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from . import catalog, ini
from .files import read_json, write_json

# Things that belong to one server and should not travel with a preset.
PERSONAL = frozenset(
    {
        "ServerName",
        "ServerDescription",
        "ServerPassword",
        "AdminPassword",
        "PublicIP",
        "PublicPort",
        "RESTAPIEnabled",
        "RESTAPIPort",
        "RCONEnabled",
        "RCONPort",
        "Region",
        "BanListURL",
        "bUseAuth",
        "LogFormatType",
    }
)


@dataclass(frozen=True, slots=True)
class Preset:
    """A named set of world settings."""

    strName: str
    strHelp: str
    dicValues: Mapping[str, str]
    pthLocation: Path | None = None


def _values(**varNumbers: float | str | bool) -> dict[str, str]:
    """Writes the values the way the settings file does."""
    return {strKey: catalog.to_raw(catalog.BY_KEY[strKey], varValue) for strKey, varValue in varNumbers.items()}


BUILT_IN: tuple[Preset, ...] = (
    Preset(
        "Standard",
        "Every setting back to the server's own defaults.",
        {objSetting.strKey: objSetting.strDefault for objSetting in catalog.SETTINGS if objSetting.strKey not in PERSONAL},
    ),
    Preset(
        "Relaxed",
        "Faster levels and eggs, more items, and nothing lost on death.",
        _values(
            ExpRate=2,
            PalCaptureRate=1.5,
            PalEggDefaultHatchingTime=0.25,
            CollectionDropRate=2,
            EnemyDropItemRate=2,
            WorkSpeedRate=1.5,
            ItemWeightRate=0.5,
            PlayerDamageRateDefense=0.7,
            PlayerStomachDecreaceRate=0.5,
            PalStomachDecreaceRate=0.5,
            EquipmentDurabilityDamageRate=0.5,
            BuildObjectDeteriorationDamageRate=0,
            DeathPenalty="None",
        ),
    ),
    Preset(
        "Tough",
        "Slower levels, harder hits, and everything dropped on death.",
        _values(
            ExpRate=0.5,
            PalCaptureRate=0.8,
            CollectionDropRate=0.8,
            EnemyDropItemRate=0.8,
            PlayerDamageRateDefense=2,
            PlayerDamageRateAttack=0.8,
            PlayerStomachDecreaceRate=1.3,
            DeathPenalty="All",
        ),
    ),
    Preset(
        "PvP",
        "Pocketpair's recommended PvP rules. PvP on servers is still a trial feature.",
        _values(
            bIsPvP=True,
            bEnablePlayerToPlayerDamage=True,
            bEnableDefenseOtherGuildPlayer=True,
            bAllowEnhanceStat_Health=False,
            bAllowEnhanceStat_Attack=False,
            bEnableFastTravelOnlyBaseCamp=True,
            bExistPlayerAfterLogout=True,
            bIsStartLocationSelectByMap=True,
            bCanPickupOtherGuildDeathPenaltyDrop=True,
            DeathPenalty="All",
        ),
    ),
    Preset(
        "Smoother",
        "Fewer items left on the ground, and Pals kept in sync over a shorter distance.",
        _values(
            DropItemMaxNum=1500,
            DropItemAliveMaxHours=0.5,
            ServerReplicatePawnCullDistance=10000,
        ),
    ),
)


def saved(pthFolder: Path) -> list[Preset]:
    """The presets the user saved."""
    lstFound = []
    for pthLocation in sorted(pthFolder.glob("*.json")):
        varRaw = read_json(pthLocation)
        if isinstance(varRaw, dict) and isinstance(varRaw.get("settings"), dict):
            lstFound.append(
                Preset(str(varRaw.get("name") or pthLocation.stem), "Saved by you.", known(varRaw["settings"]), pthLocation)
            )
    return lstFound


def named(pthFolder: Path, strName: str) -> Preset | None:
    """The preset with this name, built in or saved. None when it was deleted."""
    return next((objItem for objItem in (*BUILT_IN, *saved(pthFolder)) if objItem.strName == strName), None)


def known(dicValues: Mapping[str, object]) -> dict[str, str]:
    """Keep only real settings, checked, and nothing personal to a server."""
    dicResult = {}
    for strKey, varRaw in dicValues.items():
        objSetting = catalog.BY_KEY.get(str(strKey))
        if objSetting is None or strKey in PERSONAL:
            continue
        try:
            dicResult[objSetting.strKey] = catalog.to_raw(objSetting, catalog.to_python(objSetting, str(varRaw)))
        except catalog.SettingError:
            continue
    return dicResult


def save(pthFolder: Path, strName: str, dicValues: Mapping[str, str]) -> Path:
    """Saves a preset under a name that is safe as a file name."""
    strName = strName.strip()
    strStem = re.sub(r"[^\w\- ]", "", strName).strip()[:60]
    if not strStem:
        raise ValueError("Give the preset a name.")
    pthLocation = pthFolder / f"{strStem}.json"
    write_json(pthLocation, {"name": strName, "settings": known(dicValues)})
    return pthLocation


@dataclass(slots=True)
class Found:
    """What was in a file with settings, sorted by what can be done with it."""

    dicValues: dict[str, str] = field(default_factory=dict)
    # The same for what belongs to one server: its name, passwords and ports.
    dicPersonal: dict[str, str] = field(default_factory=dict)
    # Old or misspelled names, with the ones they have now.
    dicRenamed: dict[str, str] = field(default_factory=dict)
    # Names the game does not have, and settings with a value it would not take.
    lstGone: list[str] = field(default_factory=list)
    lstWrong: list[str] = field(default_factory=list)


def _sort_out(dicRaw: Mapping[str, object]) -> Found:
    """Checks every value, and gives old names their new ones. A setting under its right name always counts more."""
    objFound, dicKnown = Found(), {strKey.lower(): strKey for strKey in catalog.BY_KEY}
    for strKey, varRaw in sorted(dicRaw.items(), key=lambda tupOne: tupOne[0] not in catalog.BY_KEY):
        strRight = strKey if strKey in catalog.BY_KEY else catalog.meant(strKey, dicKnown)
        if strRight is None:
            objFound.lstGone.append(strKey)
            continue
        dicPlace = objFound.dicPersonal if strRight in PERSONAL else objFound.dicValues
        if strRight in dicPlace:
            continue
        objSetting = catalog.BY_KEY[strRight]
        try:
            varValue = catalog.to_python(objSetting, str(varRaw))
            if objSetting.enmType is catalog.Type.CHOICE and varValue not in dict(objSetting.tupChoices):
                raise catalog.SettingError
            dicPlace[strRight] = catalog.to_raw(objSetting, varValue)
        except catalog.SettingError:
            objFound.lstWrong.append(strRight)
            continue
        if strRight != strKey:
            objFound.dicRenamed[strKey] = strRight
    return objFound


def _from_amp(strText: str) -> dict[str, object]:
    """The settings in AMP's own file: most of them in one line, and two that AMP has for every game."""
    dicLines = dict(strLine.partition("=")[::2] for strLine in strText.splitlines() if "=" in strLine)
    try:
        varAll = json.loads(dicLines.get("App.AppSettings", "{}"))
    except ValueError:
        varAll = {}
    # AMP also keeps things there that are none of the game, and words in curly brackets that it replaces at the start.
    dicAll = {strKey: varRaw for strKey, varRaw in varAll.items() if strKey in catalog.BY_KEY and "{{" not in str(varRaw)}
    for strLine, strKey in (("App.MaxUsers", "ServerPlayerMaxNum"), ("App.RemoteAdminPassword", "AdminPassword")):
        if dicAll and dicLines.get(strLine, "").strip():
            dicAll[strKey] = dicLines[strLine].strip()
    return dicAll


def bring(pthLocation: Path) -> Found:
    """Reads settings from a server's settings file, AMP's own file, a preset, or a co-op world's own rules."""
    dicRaw: Mapping[str, object]
    strKind = pthLocation.suffix.lower()
    if strKind == ".json":
        varRaw = read_json(pthLocation)
        if not isinstance(varRaw, dict) or not isinstance(varRaw.get("settings"), dict):
            raise ValueError("That file is not a settings preset.")
        dicRaw = varRaw["settings"]
    elif strKind == ".sav":
        from .worlds.options import read_options
        from .worlds.savefile import open_file

        dicRaw = read_options(open_file(pthLocation).bytData).dicWorld
    else:
        strText, _ = ini.read_text(pthLocation)
        dicRaw = _from_amp(strText) if strKind == ".kvp" else ini.understand(strText, catalog.BY_KEY).dicValues
    objFound = _sort_out(dicRaw)
    if not objFound.dicValues and not objFound.dicPersonal:
        raise ValueError("No Palworld settings were found in that file.")
    return objFound


def import_file(pthLocation: Path) -> dict[str, str]:
    """The settings in a file without anything personal to a server."""
    return bring(pthLocation).dicValues
