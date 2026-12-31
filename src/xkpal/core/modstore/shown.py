"""Puts what belongs together on one line, so that a mod with ten files is one mod in the list."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from .. import mods
from ..layout import ServerLayout
from .keeper import FILE, Keeper, Kept

SOURCES = {"nexus": "Nexus Mods", "thunderstore": "Thunderstore", FILE: "A file"}


@dataclass(frozen=True, slots=True)
class Shown:
    """One mod in the list, with everything on the server that belongs to it."""

    tupMods: tuple[mods.Mod, ...]
    objKept: Kept | None = None

    @property
    def strName(self) -> str:
        """The name people know it by."""
        return self.objKept.strName if self.objKept is not None else self.tupMods[0].strName

    @property
    def strMark(self) -> str:
        """What a set of mods remembers it by. It stays the same when it is turned off, and after an update."""
        if self.objKept is not None:
            return self.objKept.strId
        objMod = self.tupMods[0]
        return objMod.strPackage or f"{objMod.strKind}/{objMod.pthLocation.name.removesuffix(mods.OFF)}"

    @property
    def strKind(self) -> str:
        """The kind, or the kinds when there are several in one package."""
        return " and ".join(dict.fromkeys(str(objMod.strKind) for objMod in self.tupMods))

    @property
    def strVersion(self) -> str:
        """The version, as far as it is known."""
        strKept = self.objKept.strVersion if self.objKept is not None else ""
        return strKept or next((objMod.strVersion for objMod in self.tupMods if objMod.strVersion), "")

    @property
    def strFrom(self) -> str:
        """Where it came from. Nothing for what was there before this app looked after the mods."""
        return SOURCES.get(self.objKept.strSource, "") if self.objKept is not None else ""

    @property
    def on(self) -> bool:
        """Says if any of it is loaded by the server."""
        return any(objMod.blnEnabled for objMod in self.tupMods)

    @property
    def can_switch(self) -> bool:
        """Says if it can be turned on and off."""
        return any(objMod.can_switch for objMod in self.tupMods)

    @property
    def for_server(self) -> bool:
        """Says if any of it does something on a server."""
        return any(objMod.blnServerReady for objMod in self.tupMods)


def gather(objLayout: ServerLayout, itrMods: Iterable[mods.Mod], objKeeper: Keeper) -> list[Shown]:
    """Sorts the mods that were found by the package they came in. What came some other way stands alone."""
    lstKept = objKeeper.kept(objLayout)
    lstShown: list[Shown] = []
    dicTogether: dict[str, list[mods.Mod]] = {}
    for objMod in itrMods:
        # A loader has the mods of others inside its folder, but never belongs to one of them.
        objKept = objKeeper.holder(objLayout, objMod.pthLocation, lstKept) if objMod.can_switch else None
        if objKept is None:
            lstShown.append(Shown((objMod,)))
        else:
            dicTogether.setdefault(objKept.strId, []).append(objMod)
    lstShown += [Shown(tuple(dicTogether[objKept.strId]), objKept) for objKept in lstKept if objKept.strId in dicTogether]
    return sorted(lstShown, key=lambda objShown: (objShown.can_switch, objShown.strName.lower()))
