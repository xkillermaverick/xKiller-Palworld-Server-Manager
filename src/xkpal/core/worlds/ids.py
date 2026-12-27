"""Finds every place in a save where a player's ID stands, and writes another one there.

Searching for the ID and replacing it would ruin a co-op world. The host's ID there is a one with zeros in front, which
stands in thousands of places by chance, and every Pal carries it in its label, where it only means "a Pal". So each
place is judged by what it is:

- values with "Player" in their name,
- the pair of a player's ID and that player's own character, wherever it stands,
- the leader, the members and the map marks of guilds,
- who built an object, locked a chest or dropped a bag.

An ID that is not the host's is long and random, so it means the player wherever it stands, and is changed everywhere.
"""

from __future__ import annotations

from bisect import bisect_left
from collections import Counter
from collections.abc import Mapping, Set
from dataclasses import dataclass, field

from xkpal.core.worlds.groups import read_group
from xkpal.core.worlds.tags import (
    HOST,
    ID_SIZE,
    NOBODY,
    Tag,
    TagError,
    id_at,
    id_bytes,
    inside,
    items,
    list_end,
    map_start,
    number_at,
    raw_bytes,
    read_header,
    solid,
    starts_list,
    tag_map,
    text_at,
    value,
)

# Who built an object: after four IDs, two numbers, ten numbers of eight bytes and three more IDs.
_BUILDER = 200
# The place in nature that put an object there, for treasure and rocks. Nobody built those, but a co-op world still
# writes the host's ID, where a server writes none.
_NATURE = 168
_LOOSE = ("commondropitem", "meteor")
# After an object's own two IDs and one number: who locked the chest, owns the bag, or may pick the thing up.
_OWNER = 36
_OWNED = ("itemchest", "itembooth", "palbooth", "deathpenaltychest", "commondropitem", "palegg", "guildchest")
# These two hold a player's ID in a different place, so they have a rule of their own.
_SIGN = "signboard"
_DROPPED = "droppedcharacter"
# One player who opened a password lock: the ID and two numbers.
_LOCK_SIZE = 24


def host_like(bytId: bytes) -> bool:
    """Says if an ID is too plain to be recognized on its own."""
    return bytId.count(0) >= ID_SIZE - 2


@dataclass(slots=True)
class Places:
    """Where players' IDs stand in one save."""

    # The place, and what it is.
    dicFound: dict[int, str] = field(default_factory=dict)
    # Labels of Pals. They look like the host's ID and must stay.
    intPals: int = 0
    # Parts that could not be read, so an ID there may have been missed.
    lstUnread: list[str] = field(default_factory=list)

    def counted(self) -> dict[str, int]:
        """How many of each kind."""
        return dict(Counter(self.dicFound.values()))


class _Search:
    """One walk through a save. Only enters parts that hold one of the IDs, so big worlds stay quick."""

    def __init__(self, bytData: bytes | bytearray, setIds: Set[bytes], setBodies: Set[bytes]) -> None:
        """Notes every place where one of the IDs could stand."""
        self.bytData = bytData
        self.setBodies = setBodies
        self.objPlaces = Places()
        self.lstHits: list[int] = []
        for bytId in setIds - {NOBODY}:
            blnPlain = host_like(bytId)
            intAt = bytData.find(bytId)
            while intAt >= 0:
                self.lstHits.append(intAt)
                if not blnPlain:
                    self.objPlaces.dicFound[intAt] = "elsewhere"
                intAt = bytData.find(bytId, intAt + 1)
        self.lstHits.sort()

    def _any(self, intAt: int, intEnd: int) -> bool:
        """Says if one of the IDs may stand in this part."""
        intPlace = bisect_left(self.lstHits, intAt)
        return intPlace < len(self.lstHits) and self.lstHits[intPlace] < intEnd

    def _hit(self, intAt: int) -> bool:
        """Says if one of the IDs stands exactly here."""
        intPlace = bisect_left(self.lstHits, intAt)
        return intPlace < len(self.lstHits) and self.lstHits[intPlace] == intAt

    def _note(self, intAt: int, strWhat: str) -> None:
        """Notes a place that is a player."""
        if self._hit(intAt):
            self.objPlaces.dicFound[intAt] = strWhat

    def run(self) -> Places:
        """Walks through the whole save."""
        _strClass, intAt = read_header(self.bytData)
        self._pairs()
        self._list(tag_map(self.bytData, intAt, len(self.bytData)), "")
        return self.objPlaces

    def _pairs(self) -> None:
        """A player's own character always stands right behind the player's ID."""
        for bytBody in self.setBodies:
            intAt = self.bytData.find(bytBody)
            while intAt >= 0:
                self._note(intAt - ID_SIZE, "characters")
                intAt = self.bytData.find(bytBody, intAt + 1)

    def _list(self, dicTags: Mapping[str, Tag], strPath: str) -> None:
        """One list of named values."""
        for strName, objTag in dicTags.items():
            if not self._any(objTag.intAt, objTag.intAt + objTag.intSize):
                continue
            strHere = f"{strPath}/{strName}"
            if objTag.strType == "StructProperty":
                self._struct(objTag, strName, strHere, dicTags)
            elif objTag.strType == "MapProperty":
                self._map(objTag, strHere)
            elif objTag.strType in {"ArrayProperty", "SetProperty"} and objTag.strKind == "StructProperty":
                self._array(objTag, strName, strHere)
            elif objTag.strKind == "ByteProperty" and objTag.strType == "ArrayProperty" and objTag.intSize > ID_SIZE:
                intAt, intEnd = raw_bytes(objTag)
                if starts_list(self.bytData, intAt):
                    self._list(tag_map(self.bytData, intAt, intEnd), strHere)

    def _struct(self, objTag: Tag, strName: str, strPath: str, dicAround: Mapping[str, Tag]) -> None:
        """An ID, or a list of its own."""
        if objTag.strKind == "Guid":
            blnPlayer = "player" in strName.lower() or strName == "SkinAppliedCharacterId"
            if not blnPlayer or not self._hit(objTag.intAt):
                return
            objBody = dicAround.get("InstanceId")
            if objBody is None:
                self._note(objTag.intAt, "values")
            elif id_at(self.bytData, objBody.intAt) in self.setBodies:
                self._note(objTag.intAt, "characters")
            elif id_at(self.bytData, objTag.intAt) == HOST:
                self.objPlaces.intPals += 1
        elif not solid(objTag.strKind):
            self._list(inside(self.bytData, objTag), strPath)

    def _array(self, objTag: Tag, strName: str, strPath: str) -> None:
        """A list of IDs or of structs."""
        if objTag.strType == "SetProperty":
            # A set starts with a number of its own and has no second header.
            intCount, intAt, intEnd = map_start(self.bytData, objTag)
            strKind = ""
        else:
            strKind, intCount, intAt, intEnd = items(self.bytData, objTag)
        if strKind == "Guid":
            if "player" in strName.lower():
                for intItem in range(intCount):
                    self._note(intAt + intItem * ID_SIZE, "values")
            return
        if solid(strKind):
            return
        if strPath.endswith("/MapObjectSaveData"):
            self._objects(intCount, intAt, intEnd)
            return
        for _ in range(intCount):
            dicTags, intNext = list_end(self.bytData, intAt, intEnd)
            if self._any(intAt, intNext):
                self._list(dicTags, strPath)
            intAt = intNext

    def _part(self, strType: str, intAt: int, intEnd: int) -> tuple[dict[str, Tag] | None, int]:
        """One key or value of a map, and where the next thing starts."""
        if strType == "StructProperty":
            if starts_list(self.bytData, intAt):
                return list_end(self.bytData, intAt, intEnd)
            return None, intAt + ID_SIZE
        if strType in {"NameProperty", "StrProperty", "EnumProperty"}:
            return None, text_at(self.bytData, intAt)[1]
        intSize = {"BoolProperty": 1, "ByteProperty": 1, "Int64Property": 8, "UInt64Property": 8, "DoubleProperty": 8}
        return None, intAt + intSize.get(strType, 4)

    def _map(self, objTag: Tag, strPath: str) -> None:
        """A map, whose keys can be players."""
        intCount, intAt, intEnd = map_start(self.bytData, objTag)
        blnPlayers = "player" in objTag.strName.lower()
        for _ in range(intCount):
            intKey = intAt
            dicKey, intValue = self._part(objTag.strKind, intAt, intEnd)
            dicValue, intAt = self._part(objTag.strOther, intValue, intEnd)
            if not self._any(intKey, intAt):
                continue
            if dicKey is None and blnPlayers:
                self._note(intKey, "values")
            if strPath.endswith("/CharacterSaveParameterMap") and dicKey and dicValue:
                self._character(dicKey, dicValue)
            elif strPath.endswith("/GroupSaveDataMap") and dicValue:
                self._group(dicValue)
            else:
                self._list(dicKey or {}, strPath)
                self._list(dicValue or {}, strPath)
        if intAt != intEnd:
            raise TagError(f"The list {objTag.strName!r} does not end where it should.")

    def _character(self, dicKey: Mapping[str, Tag], dicValue: Mapping[str, Tag]) -> None:
        """A player or a Pal."""
        self._list(dicKey, "/character")
        intAt, intEnd = raw_bytes(dicValue["RawData"])
        self._list(tag_map(self.bytData, intAt, intEnd), "/character")

    def _group(self, dicValue: Mapping[str, Tag]) -> None:
        """A guild."""
        intAt, intEnd = raw_bytes(dicValue["RawData"])
        try:
            objGroup = read_group(self.bytData, value(self.bytData, dicValue["GroupType"]), intAt, intEnd)
        except TagError:
            self.objPlaces.lstUnread.append("guild")
            return
        for intPlace in objGroup.lstPlaces:
            self._note(intPlace, "guilds")

    def _objects(self, intCount: int, intAt: int, intEnd: int) -> None:
        """Buildings, chests and things on the ground."""
        for _ in range(intCount):
            dicTags, intNext = list_end(self.bytData, intAt, intEnd)
            if self._any(intAt, intNext):
                self._object(dicTags)
            intAt = intNext

    def _object(self, dicTags: Mapping[str, Tag]) -> None:
        """One building or thing."""
        strKind = value(self.bytData, dicTags["MapObjectId"]).lower()
        intFrom, intTo = raw_bytes(inside(self.bytData, dicTags["Model"])["RawData"])
        blnBuilt = intTo - intFrom >= _BUILDER + ID_SIZE and not strKind.startswith(_LOOSE)
        if blnBuilt and id_at(self.bytData, intFrom + _NATURE) == NOBODY:
            self._note(intFrom + _BUILDER, "buildings")
        dicMore = inside(self.bytData, dicTags["ConcreteModel"])
        if objRaw := dicMore.get("RawData"):
            intFrom, intTo = raw_bytes(objRaw)
            intSize = intTo - intFrom
            if strKind.startswith(_OWNED) and intSize >= _OWNER + ID_SIZE:
                self._note(intFrom + _OWNER, "chests")
            elif strKind.startswith(_SIGN) and intSize >= _OWNER + ID_SIZE + 4:
                self._note(intTo - 4 - ID_SIZE, "chests")
            elif strKind.startswith(_DROPPED):
                # The place moved when a third ID was added in front.
                self._note(intFrom + (64 if intSize >= 88 else 48), "chests")
        objModules = dicMore.get("ModuleMap")
        if objModules and self._any(objModules.intAt, objModules.intAt + objModules.intSize):
            self._locks(objModules)

    def _locks(self, objTag: Tag) -> None:
        """Who opened a password lock."""
        intCount, intAt, intEnd = map_start(self.bytData, objTag)
        for _ in range(intCount):
            strModule, intAt = text_at(self.bytData, intAt)
            dicTags, intAt = list_end(self.bytData, intAt, intEnd)
            if not strModule.endswith("PasswordLock"):
                continue
            intFrom, intTo = raw_bytes(dicTags["RawData"])
            _strPassword, intFrom = text_at(self.bytData, intFrom + 1)
            for intItem in range(min(number_at(self.bytData, intFrom), (intTo - intFrom) // _LOCK_SIZE)):
                self._note(intFrom + 4 + intItem * _LOCK_SIZE, "chests")


def find_places(bytData: bytes | bytearray, setIds: Set[bytes], setBodies: Set[bytes]) -> Places:
    """Every place where one of these players stands. The bodies are the IDs of all players' own characters."""
    return _Search(bytData, setIds, setBodies).run()


def change_ids(bytData: bytearray, dicMoves: Mapping[bytes, bytes], setBodies: Set[bytes]) -> Places:
    """Gives players other IDs. Nothing is written when a part that may hold the host cannot be read.

    Two players can trade their IDs: every place is read before the first one is written.
    """
    if len(set(dicMoves.values())) != len(dicMoves) or NOBODY in dicMoves or NOBODY in dicMoves.values():
        raise ValueError("Two players cannot have the same ID.")
    objPlaces = find_places(bytData, set(dicMoves), setBodies)
    if objPlaces.lstUnread and any(host_like(bytId) for bytId in dicMoves):
        raise TagError("A guild in this world has a layout this app does not know yet, so nothing was changed.")
    dicNew = {intAt: dicMoves[id_at(bytData, intAt)] for intAt in objPlaces.dicFound}
    for intAt, bytId in dicNew.items():
        bytData[intAt : intAt + ID_SIZE] = bytId
    return objPlaces


def as_ids(dicMoves: Mapping[str, str]) -> dict[bytes, bytes]:
    """The same moves, from the way people write IDs."""
    return {id_bytes(strOld): id_bytes(strNew) for strOld, strNew in dicMoves.items()}
