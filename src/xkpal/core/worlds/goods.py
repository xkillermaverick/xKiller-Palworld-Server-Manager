"""Items: what is in a bag, a chest or a machine, and what is worn out.

A stack says only which item it is and how many. A weapon, an armor or an egg is a thing of its own, with an entry in a
second list: how worn it is, the bullets in it, the Pal in the egg. Both lists point to each other by an ID.
"""

from __future__ import annotations

import contextlib
import struct
from dataclasses import dataclass, field, replace
from typing import Any, Self
from uuid import uuid4

from xkpal.core.worlds import values
from xkpal.core.worlds.game import objGame
from xkpal.core.worlds.savefile import SaveError
from xkpal.core.worlds.splice import Splice, around
from xkpal.core.worlds.tags import ID_SIZE, NOBODY, Tag, TagError, id_bytes, id_text, items, list_end, map_start, number_at
from xkpal.core.worlds.values import Fields, Value

PART, THINGS = "ItemContainerSaveData", "DynamicItemSaveData"
_TWO, _FLOAT = struct.Struct("<ii"), struct.Struct("<f")
_NO_ID = id_text(NOBODY)
# What stands after a stack and after a thing when there is nothing to add.
_STACK_TAIL, _GAP = bytes(20), bytes(4)
_ARMOR_SIZE, _WEAPON_LEAST = 12, 20
# The version of a thing without anything special. Older worlds write none.
_VERSION = bytes.fromhex("01000000380b00de4949d7ce97df2d99c0c1c36901000000")
MOST_STACK = 999_999


@dataclass(frozen=True, slots=True)
class Stack:
    """So many of one item."""

    strItem: str
    intCount: int
    # The ID of the thing, for a weapon, an armor or an egg.
    strThing: str = _NO_ID
    # What this version of the game writes behind it. It says nothing about the item.
    bytTail: bytes = field(default=_STACK_TAIL, compare=False, repr=False)


@dataclass(frozen=True, slots=True)
class Store:
    """A bag, a chest or a machine."""

    strId: str
    intSize: int = 0
    dicStacks: dict[int, Stack] = field(default_factory=dict)
    intStart: int = 0
    intEnd: int = 0

    def free(self) -> int:
        """The first empty place."""
        intPlace = next((intOne for intOne in range(self.intSize) if intOne not in self.dicStacks), -1)
        if intPlace < 0:
            raise SaveError("There is no room left.")
        return intPlace

    def put(self, intPlace: int, objStack: Stack | None) -> Self:
        """The same store with something else in one place."""
        if not 0 <= intPlace < self.intSize:
            raise SaveError("This place is not there.")
        dicStacks = {intOne: objOne for intOne, objOne in self.dicStacks.items() if intOne != intPlace}
        return replace(self, dicStacks=dicStacks | ({intPlace: objStack} if objStack else {}))


@dataclass(frozen=True, slots=True)
class Thing:
    """A weapon, an armor or something else that is worn out by use."""

    strItem: str
    # "armor", "weapon" or "egg".
    strForm: str
    dblWear: float = 0.0
    intBullets: int = 0
    # The passive skills of a weapon, or the Pal in an egg.
    lstMore: list[str] = field(default_factory=list)
    # The whole entry, for one that comes from an older copy of the world.
    bytRaw: bytes = field(default=b"", compare=False, repr=False)


def _thing(bytRaw: bytes) -> tuple[str, Thing]:
    """One entry of the second list."""
    strId = id_text(bytRaw[ID_SIZE : 2 * ID_SIZE])
    strItem, intAt = values.text_at(bytRaw, 2 * ID_SIZE)
    intRest = len(bytRaw) - intAt
    if objGame.item(strItem).get("wears") == "unknown" or intRest < _ARMOR_SIZE:
        strPal = ""
        if intRest > _ARMOR_SIZE:
            with contextlib.suppress(TagError):
                strPal = values.text_at(bytRaw, intAt + 4)[0]
        return strId, Thing(strItem, "egg", lstMore=[strPal] if strPal else [])
    dblWear = _FLOAT.unpack_from(bytRaw, intAt + 4)[0]
    if intRest == _ARMOR_SIZE:
        return strId, Thing(strItem, "armor", dblWear)
    lstPassives, intNext = [], intAt + 16
    for _ in range(min(number_at(bytRaw, intAt + 12), 16)):
        strPassive, intNext = values.text_at(bytRaw, intNext)
        lstPassives.append(strPassive)
    return strId, Thing(strItem, "weapon", dblWear, number_at(bytRaw, intAt + 8), lstPassives)


def _worn(bytRaw: bytes, objThing: Thing) -> bytes:
    """An entry with another wear and other bullets. The rest stays as it is."""
    bytNew = bytearray(bytRaw)
    _strItem, intAt = values.text_at(bytRaw, 2 * ID_SIZE)
    if objThing.strForm in {"armor", "weapon"}:
        _FLOAT.pack_into(bytNew, intAt + 4, objThing.dblWear)
    if objThing.strForm == "weapon":
        struct.pack_into("<i", bytNew, intAt + 8, objThing.intBullets)
    return bytes(bytNew)


def _new_thing(strId: str, objThing: Thing) -> bytes:
    """The entry of a new thing. What an egg or a weapon with skills is made of only stands in its own entry."""
    if objThing.bytRaw and objThing.lstMore:
        return objThing.bytRaw
    bytMore = _GAP + _FLOAT.pack(objThing.dblWear)
    if objThing.strForm == "weapon":
        bytMore += _TWO.pack(objThing.intBullets, 0)
    return NOBODY + id_bytes(strId) + values.text(objThing.strItem) + bytMore + _GAP


def _stack(dicSlot: Fields) -> tuple[int, Stack]:
    """One place in a store. Worlds from before 2025 write it as named values."""
    if "ItemId" in dicSlot:
        dicItem = dicSlot["ItemId"].varData
        bytThing = dicItem["DynamicId"].varData["LocalIdInCreatedWorld"].varData
        objStack = Stack(dicItem["StaticId"].varData, dicSlot["StackCount"].varData, id_text(bytThing), b"")
        return dicSlot["SlotIndex"].varData, objStack
    bytRaw = dicSlot["RawData"].varData
    intPlace, intCount = _TWO.unpack_from(bytRaw)
    strItem, intAt = values.text_at(bytRaw, _TWO.size)
    intTail = intAt + 2 * ID_SIZE
    return intPlace, Stack(strItem, intCount, id_text(bytRaw[intAt + ID_SIZE : intTail]), bytRaw[intTail:])


def _with_stack(dicFrom: Fields, intPlace: int, objStack: Stack) -> Fields:
    """A place with something else in it, written like another one."""
    if "ItemId" in dicFrom:
        dicItem = dicFrom["ItemId"].varData
        dicThing = dicItem["DynamicId"].varData
        dicThing |= {"LocalIdInCreatedWorld": values.an_id(id_bytes(objStack.strThing))}
        dicItem |= {
            "StaticId": values.name(objStack.strItem),
            "DynamicId": replace(dicItem["DynamicId"], varData=dicThing),
        }
        return dicFrom | {
            "SlotIndex": values.number(intPlace),
            "ItemId": replace(dicFrom["ItemId"], varData=dicItem),
            "StackCount": values.number(objStack.intCount),
        }
    bytIds = NOBODY + id_bytes(objStack.strThing)
    bytRaw = _TWO.pack(intPlace, objStack.intCount) + values.text(objStack.strItem) + bytIds + objStack.bytTail
    return dicFrom | {"RawData": replace(dicFrom["RawData"], varData=bytRaw)}


def _filled(objStack: Stack) -> bool:
    """Says if there is anything. The save may name an empty place."""
    return objStack.intCount > 0 and objStack.strItem not in {"", "None"}


def read(bytData: bytes | bytearray, objMap: Tag) -> dict[str, Store]:
    """All stores in a world."""
    dicStores = {}
    intCount, intAt, intEnd = map_start(bytData, objMap)
    for _ in range(intCount):
        dicKey, intAt = values.read_fields(bytData, intAt, intEnd)
        intStart = intAt
        dicValue, intAt = values.read_fields(bytData, intAt, intEnd)
        strId = id_text(dicKey["ID"].varData)
        dicStacks = {}
        for dicSlot in dicValue["Slots"].varData:
            intPlace, objStack = _stack(dicSlot)
            if _filled(objStack):
                dicStacks[intPlace] = objStack
        intSize = dicValue["SlotNum"].varData if "SlotNum" in dicValue else len(dicValue["Slots"].varData)
        dicStores[strId] = Store(strId, intSize, dicStacks, intStart, intAt)
    return dicStores


def read_things(bytData: bytes | bytearray, objList: Tag, *, blnWhole: bool = False) -> dict[str, Thing]:
    """All weapons, armors and eggs in a world, and their whole entries when somebody wants to take them elsewhere."""
    dicThings = {}
    _strKind, intCount, intAt, intEnd = items(bytData, objList)
    for _ in range(intCount):
        dicOne, intAt = values.read_fields(bytData, intAt, intEnd)
        if len(dicOne["RawData"].varData) > 2 * ID_SIZE:
            strId, objThing = _thing(dicOne["RawData"].varData)
            dicThings[strId] = replace(objThing, bytRaw=dicOne["RawData"].varData) if blnWhole else objThing
    return dicThings


def takes_new(bytData: bytes | bytearray, objList: Tag) -> bool:
    """Says if new things can be written. Worlds from before 2025 name every part of one, which the game changed since."""
    _strKind, intCount, intAt, intEnd = items(bytData, objList)
    return not intCount or list_end(bytData, intAt, intEnd)[0].keys() <= {"RawData", "CustomVersionData"}


def item_of(strItem: str) -> dict[str, Any]:
    """What is known about an item."""
    return objGame.item(strItem)


def make(strItem: str, intCount: int, strThing: str = "") -> tuple[Stack, Thing | None]:
    """A new stack of something, and the thing that belongs to it."""
    dicItem = objGame.item(strItem)
    if "id" not in dicItem:
        raise SaveError(f"Palworld has no {strItem}.")
    strForm = dicItem.get("wears", "")
    if strForm == "unknown":
        raise SaveError("An egg cannot be made here. Add the Pal itself.")
    if not 1 <= intCount <= (1 if strForm else MOST_STACK):
        raise SaveError("This item does not stack." if strForm else f"The number goes from 1 to {MOST_STACK}.")
    if not strForm:
        return Stack(dicItem["id"], intCount), None
    strThing = strThing or id_text(uuid4().bytes)
    return Stack(dicItem["id"], 1, strThing), Thing(dicItem["id"], strForm, float(dicItem.get("lasts", 0)))


# Writing


def write(objSplice: Splice, objWorld: Tag, objMap: Tag, dicOld: dict[str, Store], dicNew: dict[str, Store]) -> None:
    """Puts changed stores into the save."""
    for strId, objStore in dicNew.items():
        dicBefore = dicOld[strId].dicStacks
        if objStore.dicStacks == dicBefore:
            continue
        dicValue, _intNext = values.take_apart(objSplice.bytData, objStore.intStart, objStore.intEnd)
        lstSlots = dicValue["Slots"].varData
        dicSlots = {_stack(dicSlot)[0]: dicSlot for dicSlot in lstSlots}
        for intPlace in dicBefore.keys() | objStore.dicStacks.keys():
            objStack = objStore.dicStacks.get(intPlace)
            if objStack == dicBefore.get(intPlace):
                continue
            if objStack is None and "SlotNum" in dicValue:
                del dicSlots[intPlace]
                continue
            dicFrom = dicSlots.get(intPlace) or (lstSlots[0] if lstSlots else _any_slot(objSplice.bytData, dicOld))
            dicSlots[intPlace] = _with_stack(dicFrom, intPlace, objStack or Stack("None", 0))
        dicValue["Slots"].varData = [dicSlots[intPlace] for intPlace in sorted(dicSlots)]
        objSplice.put(objStore.intStart, objStore.intEnd, values.write_fields(dicValue), around(objWorld, objMap))


def _any_slot(bytData: bytes | bytearray, dicStores: dict[str, Store]) -> Fields:
    """A place from any other store, to see how this world writes one."""
    for objStore in dicStores.values():
        if objStore.dicStacks:
            dicValue, _intNext = values.read_fields(bytData, objStore.intStart, objStore.intEnd)
            return dicValue["Slots"].varData[0]
    raise SaveError("There is no item in this world yet. Pick one up first.")


def write_things(objSplice: Splice, objWorld: Tag, objList: Tag, dicOld: dict[str, Thing], dicNew: dict[str, Thing]) -> None:
    """Puts changed, new and removed things into the save."""
    if dicOld == dicNew:
        return
    _strKind, intCount, intAt, intEnd = items(objSplice.bytData, objList)
    # The list repeats its own size, 25 bytes and the name of the kind before the first item.
    intSizeAt = _items_size_at(objSplice.bytData, objList)
    lstSizes = (*around(objWorld, objList), (intSizeAt, struct.Struct("<q")))
    setNames: set[str] = set()
    for _ in range(intCount):
        intStart = intAt
        dicOne, intAt = values.read_fields(objSplice.bytData, intAt, intEnd)
        bytRaw = dicOne["RawData"].varData
        setNames = set(dicOne)
        strId = id_text(bytRaw[ID_SIZE : 2 * ID_SIZE]) if len(bytRaw) > 2 * ID_SIZE else ""
        if strId not in dicOld:
            continue
        if strId not in dicNew:
            objSplice.put(intStart, intAt, b"", lstSizes)
            objSplice.count(objList.intAt, -1)
        elif dicNew[strId] != dicOld[strId]:
            dicOne["RawData"].varData = _worn(bytRaw, dicNew[strId])
            objSplice.put(intStart, intAt, values.write_fields(dicOne), lstSizes)
    for strId in (strOne for strOne in dicNew if strOne not in dicOld):
        dicMade: dict[str, Any] = {"RawData": Value("ArrayProperty", _new_thing(strId, dicNew[strId]), "ByteProperty")}
        if "CustomVersionData" in setNames or not setNames:
            dicMade["CustomVersionData"] = Value("ArrayProperty", _VERSION, "ByteProperty")
        objSplice.put(intEnd, intEnd, values.write_fields(dicMade), lstSizes)
        objSplice.count(objList.intAt, 1)


def _items_size_at(bytData: bytes | bytearray, objList: Tag) -> int:
    """Where a list of structs says how many bytes its items take."""
    _strName, intAt = values.text_at(bytData, objList.intAt + 4)
    strType, intAt = values.text_at(bytData, intAt)
    if strType != "StructProperty":
        raise TagError("A list does not begin as it should.")
    return intAt
