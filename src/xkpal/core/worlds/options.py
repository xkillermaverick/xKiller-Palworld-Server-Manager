"""Turns a co-op world's own settings file into the server's settings, and back.

A co-op world keeps its settings in `WorldOption.sav`, a server in `PalWorldSettings.ini`. When a world with the first
file is put on a server, that file wins and the server's own settings are ignored, which confuses everybody. So the
values are carried over, and the file is set aside.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

from xkpal.core import catalog, ini
from xkpal.core.catalog import Type
from xkpal.core.worlds import build
from xkpal.core.worlds.people import OPTIONS
from xkpal.core.worlds.savefile import SaveError, SaveFile, open_file
from xkpal.core.worlds.tags import TagError, inside, read_header, tag_map, value

_CLASS = "/Script/Pal.PalWorldOptionSaveGame"
_VERSION = 101
_KINDS = {
    "Difficulty": "EPalOptionWorldDifficulty",
    "RandomizerType": "EPalRandomizerType",
    "DeathPenalty": "EPalOptionWorldDeathPenalty",
    "LogFormatType": "EPalLogFormatType",
    "CrossplayPlatforms": "EPalAllowConnectPlatform",
}
_NAMES = {"AdditionalDropItemWhenPlayerKillingInPvPMode"}
# How a server is reached and who runs it. A co-op world has these too, but only with the game's own defaults.
_SERVER_GROUPS = {"server", "network"}
# Only means something in a co-op world, or means something else there. A server always takes the single values.
_ONLY_COOP = {"bIsMultiplay", "CoopPlayerMaxNum", "Difficulty"}
# The two files do not agree on capital letters everywhere.
_BY_SMALL = {strKey.lower(): strKey for strKey in catalog.BY_KEY}


@dataclass(slots=True)
class Options:
    """The settings of a co-op world."""

    # What carries over to a server, written the way the server's file wants it.
    dicWorld: dict[str, str] = field(default_factory=dict)
    # What the co-op world says about names, passwords and ports. The server's own values are better.
    dicServer: dict[str, str] = field(default_factory=dict)
    # Settings this app does not know. A newer game may have them.
    lstUnknown: list[str] = field(default_factory=list)


def _as_raw(strKey: str, varValue: object) -> str:
    """One value the way the server's file wants it."""
    objSetting = catalog.BY_KEY[strKey]
    if isinstance(varValue, list):
        varValue = [str(strOne).rpartition("::")[2] for strOne in varValue]
    elif objSetting.enmType is Type.CHOICE:
        varValue = str(varValue).rpartition("::")[2]
    if objSetting.enmType in (Type.INT, Type.RATE):
        # The game accepts what it wrote itself, even where the server's file has a limit.
        dblNumber = float(str(varValue))
        return str(round(dblNumber)) if objSetting.enmType is Type.INT else f"{dblNumber:.6f}"
    return catalog.to_raw(objSetting, varValue)


def read_options(bytData: bytes | bytearray) -> Options:
    """Reads an opened `WorldOption.sav`."""
    objOptions = Options()
    try:
        _strClass, intAt = read_header(bytData)
        dicTop = tag_map(bytData, intAt, len(bytData))
        dicSettings = inside(bytData, inside(bytData, dicTop["OptionWorldData"])["Settings"])
    except (TagError, KeyError) as excWhy:
        raise SaveError("This is not a world's settings file, or it is damaged.") from excWhy
    for strWritten, objTag in dicSettings.items():
        strKey = _BY_SMALL.get(strWritten.lower(), strWritten)
        if strKey in _ONLY_COOP:
            continue
        if strKey not in catalog.BY_KEY:
            objOptions.lstUnknown.append(strKey)
            continue
        try:
            strRaw = _as_raw(strKey, value(bytData, objTag))
        except (TagError, catalog.SettingError, ValueError):
            objOptions.lstUnknown.append(strKey)
            continue
        blnServer = catalog.BY_KEY[strKey].strGroup in _SERVER_GROUPS
        (objOptions.dicServer if blnServer else objOptions.dicWorld)[strKey] = strRaw
    return objOptions


def options_of(pthWorld: Path) -> Options | None:
    """The settings a world folder carries, or nothing."""
    pthFile = pthWorld / OPTIONS
    return read_options(open_file(pthFile).bytData) if pthFile.is_file() else None


def _part(strKey: str, strRaw: str) -> bytes:
    """One setting the way the game's own file wants it."""
    objSetting = catalog.BY_KEY[strKey]
    varValue = catalog.to_python(objSetting, strRaw)
    if isinstance(varValue, bool):
        return build.flag(strKey, varValue)
    if isinstance(varValue, list):
        if strKind := _KINDS.get(strKey):
            return build.many(strKey, "EnumProperty", [f"{strKind}::{strOne}" for strOne in varValue])
        return build.many(strKey, "NameProperty", varValue)
    if isinstance(varValue, int):
        return build.whole(strKey, varValue)
    if isinstance(varValue, float):
        return build.decimal(strKey, varValue)
    if strKind := _KINDS.get(strKey):
        return build.choice(strKey, strKind, varValue)
    return build.name(strKey, varValue) if strKey in _NAMES else build.words(strKey, varValue)


def write_options(bytLike: bytes | bytearray, dicValues: Mapping[str, str]) -> SaveFile:
    """Makes a `WorldOption.sav` from a server's settings. Passwords stay on the server."""
    dicAll = {objSetting.strKey: objSetting.strDefault for objSetting in catalog.SETTINGS} | {
        strKey: strRaw
        for strKey, strRaw in dicValues.items()
        if strKey in catalog.BY_KEY and strKey not in catalog.SECRET_KEYS
    }
    # The game's menu calls everything "Custom" that is not one of its own mixes. Without it, it takes a mix instead.
    dicAll["Difficulty"] = "Custom"
    lstParts = [_part(strKey, strRaw) for strKey, strRaw in dicAll.items() if catalog.BY_KEY[strKey].enmType not in _APP]
    lstParts.append(build.flag("bIsMultiplay", True))
    bytSettings = build.group("Settings", "PalOptionWorldSettings", lstParts)
    bytData = build.save(
        bytLike, _CLASS, _VERSION, [build.group("OptionWorldData", "PalOptionWorldSaveData", [bytSettings])]
    )
    return SaveFile(bytData, "none")


# Kinds of value that only this app's own lists use.
_APP = (Type.WORDS, Type.LINES)


def from_text(strText: str) -> dict[str, str]:
    """The values in a server's settings file, also from a damaged one."""
    return ini.understand(strText, catalog.BY_KEY).dicValues
