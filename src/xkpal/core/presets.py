"""Ready-made and saved sets of world settings."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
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


def import_file(pthLocation: Path) -> dict[str, str]:
    """Reads settings from a server's settings file, from a preset, or from a co-op world's own rules."""
    if pthLocation.suffix.lower() == ".json":
        varRaw = read_json(pthLocation)
        if not isinstance(varRaw, dict) or not isinstance(varRaw.get("settings"), dict):
            raise ValueError("That file is not a settings preset.")
        dicValues = known(varRaw["settings"])
    elif pthLocation.suffix.lower() == ".sav":
        from .worlds.options import read_options
        from .worlds.savefile import open_file

        dicValues = known(read_options(open_file(pthLocation).bytData).dicWorld)
    else:
        strText, _ = ini.read_text(pthLocation)
        dicValues = known(ini.understand(strText, catalog.BY_KEY).dicValues)
    if not dicValues:
        raise ValueError("No Palworld settings were found in that file.")
    return dicValues
