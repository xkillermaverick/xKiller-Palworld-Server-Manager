"""Brings one player back as an older copy of the world has them. Everybody else goes on as they are.

What is needed is taken out of the copy and becomes one change of the save editor. So it can be looked at and taken back,
and is made again on the newest world when somebody saves, like every other change.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from xkpal.core.worlds import values
from xkpal.core.worlds.people import LEVEL, PLAYERS
from xkpal.core.worlds.savefile import SaveError
from xkpal.core.worlds.values import Fields

if TYPE_CHECKING:
    from xkpal.core.worlds.check import Copy
    from xkpal.core.worlds.edit import WorldEdit

# The character with everything learned and done, the Pals, and what is in the bags.
CHARACTER, PALS, ITEMS = PARTS = ("character", "pals", "items")
# Where a player's boxes and bags are, and who it is. These stay as they are now, also when the player began anew since.
_STAYS = {"PlayerUId", "IndividualId", "InventoryInfo", "inventoryInfo", "SkinInventoryInfo"}


def take_out(objCopy: Copy, strFile: str, pthFolder: Path) -> None:
    """Puts the world and one player's file from an older copy into an empty folder."""
    if not objCopy.take(LEVEL, pthFolder / LEVEL):
        raise SaveError("This copy cannot be opened.")
    if not objCopy.take(f"{PLAYERS}/{strFile}", pthFolder / PLAYERS / strFile):
        raise SaveError("This player is not in that copy.")


def wanted(objThen: WorldEdit, strPlayer: str, setParts: set[str]) -> dict[str, Any]:
    """The change that brings these parts of a player back."""
    objFolk = objThen.objNow.dicFolks.get(strPlayer)
    if objFolk is None:
        raise SaveError("This player is not in that copy.")
    dicChange: dict[str, Any] = {"do": "recall", "id": strPlayer}
    if CHARACTER in setParts:
        dicChange |= {"body": objThen.raw_of(objThen.body(strPlayer)), "file": objThen.raw_file(strPlayer)}
    if PALS in setParts:
        dicChange["pals"] = [
            (objPal.strId, blnTeam, objPal.intPlace, objThen.raw_of(objPal))
            for blnTeam, strBox in ((True, objFolk.strTeam), (False, objFolk.strPalbox))
            for objPal in objThen.pals_in(strBox)
        ]
    if ITEMS in setParts:
        dicStores, dicThings = objThen.objNow.dicStores, objThen.things()
        dicChange["bags"] = {
            strBag: [
                (intPlace, objStack.strItem, objStack.intCount, objStack.strThing, dicThings.get(objStack.strThing))
                for intPlace, objStack in sorted(dicStores[strStore].dicStacks.items())
            ]
            for strBag, strStore in objFolk.dicBags.items()
            if strStore in dicStores
        }
    return dicChange


def merged(dicNow: Fields, dicThen: Fields) -> Fields:
    """The values as they were, with what says who it is and where the things are as it is now."""
    setStays = {strName for strName in dicNow if strName in _STAYS or "ContainerId" in strName}
    dicOld = {
        strName: objOne for strName, objOne in dicThen.items() if strName not in _STAYS and "ContainerId" not in strName
    }
    return {strName: objOne for strName, objOne in dicNow.items() if strName in setStays} | dicOld


def fields_in(bytRaw: bytes) -> Fields:
    """The values that `wanted` took out."""
    return values.take_apart(bytRaw, 0, len(bytRaw))[0]
