"""Remembers how everything was when the server last ran well, to see what changed before a crash."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

from .. import catalog, mods
from ..modstore.shown import Shown
from ..worldconfig import WorldConfig

# These come with the server or are looked after like add-ons.
_ADDONS = ("Mod loader", "Anti-cheat")


@dataclass(slots=True)
class Setup:
    """What a server consists of at one moment."""

    strBuild: str = ""
    dicMods: dict[str, str] = field(default_factory=dict)
    dicAddons: dict[str, str] = field(default_factory=dict)
    # Without passwords, because they never belong in a second file.
    dicWorld: dict[str, str] = field(default_factory=dict)


def look(itrMods: Iterable[Shown], strBuild: str, objWorld: WorldConfig | None, dicVersions: Mapping[str, str]) -> Setup:
    """How the server is put together now. ``dicVersions`` are the versions of the add-ons this app installed, by name."""
    objSetup = Setup(strBuild=strBuild)
    for objMod in itrMods:
        if objMod.on and objMod.strKind != mods.OWN:
            dicPlace = objSetup.dicAddons if objMod.strKind in _ADDONS else objSetup.dicMods
            dicPlace[objMod.strName] = dicVersions.get(objMod.strName) or objMod.strVersion
    if objWorld is not None:
        objSetup.dicWorld = {
            strKey: strValue
            for strKey, strValue in objWorld.raw(blnIncludeWaiting=False).items()
            if strKey not in catalog.SECRET_KEYS
        }
    return objSetup


def _pieces(strWhat: str, dicOld: dict[str, str], dicNew: dict[str, str]) -> list[str]:
    """What was added, updated or taken out."""
    lstSaid = []
    for strName, strVersion in dicNew.items():
        if strName not in dicOld:
            lstSaid.append(f"{strWhat} {strName} was added")
        elif strVersion != dicOld[strName] and strVersion and dicOld[strName]:
            lstSaid.append(f"{strWhat} {strName} went from {dicOld[strName]} to {strVersion}")
    return lstSaid + [f"{strWhat} {strName} was taken out" for strName in dicOld if strName not in dicNew]


def changes(objOld: Setup, objNew: Setup) -> list[str]:
    """The differences in words, the ones that break a server most often first."""
    lstSaid = _pieces("Mod", objOld.dicMods, objNew.dicMods) + _pieces("Add-on", objOld.dicAddons, objNew.dicAddons)
    if objOld.strBuild and objNew.strBuild and objOld.strBuild != objNew.strBuild:
        lstSaid.append(f"Palworld went from build {objOld.strBuild} to {objNew.strBuild}")
    for strKey, strValue in objNew.dicWorld.items():
        strBefore = objOld.dicWorld.get(strKey, strValue)
        if strBefore != strValue:
            objSetting = catalog.BY_KEY.get(strKey)
            strName = objSetting.strLabel if objSetting else strKey
            lstSaid.append(
                f"World setting {strName} went from {strBefore[:40] or 'nothing'} to {strValue[:40] or 'nothing'}"
            )
    return lstSaid
