"""Which chest stands where: everything at a base that holds items, and the chest a whole guild shares.

What is in them is read with the bags, in `goods`. Here is only which of those stores belongs to what.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import NamedTuple

from xkpal.core.worlds.tags import (
    ID_SIZE,
    NOBODY,
    Tag,
    id_at,
    id_text,
    inside,
    items,
    list_end,
    map_start,
    raw_bytes,
    text_at,
    value,
)

_BUILT, _SHARED = "MapObjectSaveData", "GuildExtraSaveDataMap"
# In front of the base stand the thing's own ID and the ID of what it does.
_BASE_AT = 2 * ID_SIZE
# Things that lie on the ground, and treasure of the wild. Nobody built them, also when they are close to a base.
_LOOSE = ("pickupitem", "treasurebox", "palegg", "commondropitem", "deathpenalty", "droppedcharacter", "enemycamp", "meteor")
GUILD_CHEST = "GuildChest"


class Chest(NamedTuple):
    """Something that holds items."""

    # The ID of what is in it.
    strStore: str
    # The game's name for the building.
    strKind: str
    # The base it stands at. For the chest of a guild, the ID of the guild.
    strWhere: str


def _store_in(bytData: bytes | bytearray, objModules: Tag) -> str:
    """The store of a building, or nothing for one that holds no items."""
    intCount, intAt, intEnd = map_start(bytData, objModules)
    for _ in range(intCount):
        strModule, intAt = text_at(bytData, intAt)
        dicModule, intAt = list_end(bytData, intAt, intEnd)
        if strModule.endswith("::ItemContainer"):
            intFrom, intTo = raw_bytes(dicModule["RawData"])
            return id_text(id_at(bytData, intFrom)) if intTo - intFrom >= ID_SIZE else ""
    return ""


def _built(bytData: bytes | bytearray, objList: Tag) -> list[Chest]:
    """Everything that was built at a base and holds items."""
    lstChests = []
    _strKind, intCount, intAt, intEnd = items(bytData, objList)
    for _ in range(intCount):
        dicThing, intAt = list_end(bytData, intAt, intEnd)
        strKind = value(bytData, dicThing["MapObjectId"])
        intFrom, intTo = raw_bytes(inside(bytData, dicThing["Model"])["RawData"])
        if strKind.lower().startswith(_LOOSE) or intTo - intFrom < _BASE_AT + ID_SIZE:
            continue
        bytBase = id_at(bytData, intFrom + _BASE_AT)
        objModules = inside(bytData, dicThing["ConcreteModel"]).get("ModuleMap")
        if bytBase != NOBODY and objModules and (strStore := _store_in(bytData, objModules)):
            lstChests.append(Chest(strStore, strKind, id_text(bytBase)))
    return lstChests


def _shared(bytData: bytes | bytearray, objMap: Tag) -> list[Chest]:
    """The one chest of each guild that all its bases open."""
    lstChests = []
    intCount, intAt, intEnd = map_start(bytData, objMap)
    for _ in range(intCount):
        strGuild = id_text(id_at(bytData, intAt))
        dicMore, intAt = list_end(bytData, intAt + ID_SIZE, intEnd)
        if "GuildItemStorage" in dicMore:
            intFrom, _intTo = raw_bytes(inside(bytData, dicMore["GuildItemStorage"])["RawData"])
            lstChests.append(Chest(id_text(id_at(bytData, intFrom)), GUILD_CHEST, strGuild))
    return lstChests


def read(bytData: bytes | bytearray, dicParts: Mapping[str, Tag]) -> list[Chest]:
    """All chests of all bases and guilds, each once."""
    lstChests = _built(bytData, dicParts[_BUILT]) if _BUILT in dicParts else []
    lstChests += _shared(bytData, dicParts[_SHARED]) if _SHARED in dicParts else []
    return list({objChest.strStore: objChest for objChest in lstChests}.values())
