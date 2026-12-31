"""The save editor: a world that is open for changes.

`WorldEdit` reads a world once and says what is in it. Every change is a small dictionary such as
``{"do": "pal", "id": "...", "set": {"level": 50}}``. It is checked at once, can be taken back, and touches nothing on the
disk. `write` puts all changes into the save, reads the result again, and compares: what nobody changed has to be the
same bytes as before.

Because changes are plain dictionaries, they can be made while the server runs, and be done again on the world as it is
when the server has stopped. The control panel sends the same ones.
"""

from __future__ import annotations

import struct
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any
from uuid import uuid4

from xkpal.core.worlds import beings, boxes, chests, goods, guilds, palfile, recall, values
from xkpal.core.worlds.beings import Details
from xkpal.core.worlds.boxes import Box
from xkpal.core.worlds.goods import Stack, Store, Thing
from xkpal.core.worlds.guilds import Guild
from xkpal.core.worlds.people import LEVEL, WorldInfo, player_files, read_people
from xkpal.core.worlds.savefile import SaveError, SaveFile, open_file
from xkpal.core.worlds.splice import Splice, around, hidden
from xkpal.core.worlds.tags import (
    ID_SIZE,
    NOBODY,
    Tag,
    TagError,
    id_at,
    id_bytes,
    id_text,
    inside,
    list_end,
    map_start,
    number_at,
    raw_bytes,
    read_header,
    tag_map,
)
from xkpal.core.worlds.values import Fields

type Change = dict[str, Any]

_CHARACTERS, _GROUPS, _BASES = "CharacterSaveParameterMap", "GroupSaveDataMap", "BaseCampSaveData"
_SELF = "SaveParameter"
_NO_ID = id_text(NOBODY)
# A player's own bags, by the name the save has for them.
BAGS = {
    "bag": "CommonContainerId",
    "key items": "EssentialContainerId",
    "weapons": "WeaponLoadOutContainerId",
    "armor": "PlayerEquipArmorContainerId",
    "food": "FoodEquipContainerId",
}
# What is in the player's own file. Everything else about a player is in the world.
_POINTS = {"technology": "TechnologyPoint", "ancient": "bossTechnologyPoint"}
_MOST_POINTS, _MOST_CLONES = 99_999, 100
# The world keeps a base's workers behind 16 bytes of ID, 80 of place, and 2 of orders.
_WORKERS_AT = ID_SIZE + 80 + 2


@dataclass(frozen=True, slots=True)
class Being:
    """A player's character or a Pal. A change makes a new one, so the old one can come back."""

    strId: str
    blnPerson: bool
    dicShown: Details
    # The player's ID in its label. A Pal has none, or the one all hosts have.
    strPlayer: str = _NO_ID
    strGroup: str = _NO_ID
    strBox: str = _NO_ID
    intPlace: int = 0
    # Where the pair is in the save, and where its own values are.
    intStart: int = -1
    intEnd: int = -1
    objRaw: Tag | None = None
    # As it is to be, if somebody changed it. ``strLike``: whose pair a new one is made from.
    bytNew: bytes = b""
    strLike: str = ""


@dataclass(frozen=True, slots=True)
class Base:
    """A base, and the box its workers are in."""

    strId: str
    strGroup: str
    strBox: str


@dataclass(frozen=True, slots=True)
class Folk:
    """What a player's own file says."""

    strId: str
    strTeam: str = _NO_ID
    strPalbox: str = _NO_ID
    dicBags: dict[str, str] = field(default_factory=dict)
    dicPoints: dict[str, int] = field(default_factory=dict)
    lstTechnology: list[str] = field(default_factory=list)
    # All values of the file, when they come from an older copy of the world.
    bytSelf: bytes = field(default=b"", compare=False, repr=False)


@dataclass(slots=True)
class State:
    """Everything that can change."""

    dicBeings: dict[str, Being]
    dicBoxes: dict[str, Box]
    dicStores: dict[str, Store]
    dicThings: dict[str, Thing]
    dicFolks: dict[str, Folk]
    dicGuilds: dict[str, Guild]

    def copy(self) -> State:
        """The same again. What is inside never changes, so only the lists have to be new."""
        return State(
            dict(self.dicBeings),
            dict(self.dicBoxes),
            dict(self.dicStores),
            dict(self.dicThings),
            dict(self.dicFolks),
            dict(self.dicGuilds),
        )


def _world(bytData: bytearray) -> tuple[Tag, dict[str, Tag]]:
    """The world itself, and its parts."""
    _strClass, intAt = read_header(bytData)
    dicTop = tag_map(bytData, intAt, len(bytData))
    if "worldSaveData" not in dicTop:
        raise SaveError("This file is a save, but not a world.")
    return dicTop["worldSaveData"], inside(bytData, dicTop["worldSaveData"])


def _box_of(dicSelf: Fields) -> tuple[str, int]:
    """In which box a Pal is, and at which place."""
    dicSlot = beings.get(dicSelf, "SlotId") or beings.get(dicSelf, "SlotID")
    if not isinstance(dicSlot, dict):
        return _NO_ID, 0
    return id_text(beings.get(dicSlot["ContainerId"].varData, "ID", NOBODY)), beings.get(dicSlot, "SlotIndex", 0)


def _being(strId: str, bytRaw: bytes | bytearray, intFrom: int, intTo: int) -> Being:
    """Somebody, from the values in the save or from changed ones."""
    dicTop, intNext = values.read_fields(bytRaw, intFrom, intTo)
    dicSelf: Fields = dicTop[_SELF].varData
    blnPerson = bool(beings.get(dicSelf, "IsPlayer", False))
    strBox, intPlace = _box_of(dicSelf)
    # After the values there are four empty bytes and the ID of the group.
    bytGroup = bytes(bytRaw[intNext + 4 : intNext + 4 + ID_SIZE])
    return Being(
        strId,
        blnPerson,
        beings.person(dicSelf) if blnPerson else beings.pal(dicSelf),
        strGroup=id_text(bytGroup) if len(bytGroup) == ID_SIZE else _NO_ID,
        strBox=strBox,
        intPlace=intPlace,
    )


class WorldEdit:
    """One world, open for changes."""

    def __init__(self, pthWorld: Path, fncShow: Callable[[float], None] | None = None) -> None:
        """Opens a world and reads all of it."""
        self.pthWorld = pthWorld
        self.objSave = open_file(pthWorld / LEVEL, fncShow)
        self.objInfo: WorldInfo = read_people(pthWorld, self.objSave)
        self.dicFiles = player_files(pthWorld)
        try:
            self._objWorld, self._dicParts = _world(self.objSave.bytData)
            self.lstBases = self._bases()
            self.lstChests = chests.read(self.objSave.bytData, self._dicParts)
            self.objFirst = self._read()
        except (TagError, KeyError, IndexError, struct.error) as excWhy:
            raise SaveError(f"The world opens, but the editor cannot read all of it. {excWhy}") from excWhy
        self.objNow = self.objFirst.copy()
        self.lstChanges: list[Change] = []
        self._lstBefore: list[State] = []

    # Reading

    def _read(self) -> State:
        """Everything that can change."""
        bytData, dicParts = self.objSave.bytData, self._dicParts
        return State(
            self._beings(),
            boxes.read(bytData, dicParts[boxes.PART]) if boxes.PART in dicParts else {},
            goods.read(bytData, dicParts[goods.PART]) if goods.PART in dicParts else {},
            goods.read_things(bytData, dicParts[goods.THINGS]) if goods.THINGS in dicParts else {},
            {strId: _folk(strId, _file_values(open_file(pthFile))[1]) for strId, pthFile in self.dicFiles.items()},
            guilds.read(bytData, self._objWorld, dicParts[_GROUPS]) if _GROUPS in dicParts else {},
        )

    def _beings(self) -> dict[str, Being]:
        """All players and Pals."""
        bytData, dicBeings = self.objSave.bytData, {}
        intCount, intAt, intEnd = map_start(bytData, self._dicParts[_CHARACTERS])
        for _ in range(intCount):
            intStart = intAt
            dicKey, intAt = list_end(bytData, intAt, intEnd)
            dicValue, intAt = list_end(bytData, intAt, intEnd)
            strId = id_text(id_at(bytData, dicKey["InstanceId"].intAt))
            dicBeings[strId] = replace(
                _being(strId, bytData, *raw_bytes(dicValue["RawData"])),
                strPlayer=id_text(id_at(bytData, dicKey["PlayerUId"].intAt)),
                intStart=intStart,
                intEnd=intAt,
                objRaw=dicValue["RawData"],
            )
        return dicBeings

    def _bases(self) -> list[Base]:
        """All bases."""
        if _BASES not in self._dicParts:
            return []
        bytData, lstBases = self.objSave.bytData, []
        intCount, intAt, intEnd = map_start(bytData, self._dicParts[_BASES])
        for _ in range(intCount):
            strId = id_text(id_at(bytData, intAt))
            dicBase, intAt = list_end(bytData, intAt + ID_SIZE, intEnd)
            intFrom, _intTo = raw_bytes(dicBase["RawData"])
            # ID, name, one byte, a place of 80 bytes, how far it reaches, and then the guild.
            _strName, intGroup = values.text_at(bytData, intFrom + ID_SIZE)
            dicBoss = inside(bytData, dicBase["WorkerDirector"])
            strBox = id_text(id_at(bytData, raw_bytes(dicBoss["RawData"])[0] + _WORKERS_AT))
            lstBases.append(Base(strId, id_text(id_at(bytData, intGroup + 1 + 80 + 4)), strBox))
        return lstBases

    def pals_in(self, strBox: str) -> list[Being]:
        """The Pals in a box, in their order."""
        objBox = self.objNow.dicBoxes.get(strBox)
        dicBeings = self.objNow.dicBeings
        lstPals = sorted(objBox.dicPlaces.items()) if objBox else []
        return [dicBeings[strOne] for _intPlace, strOne in lstPals if strOne in dicBeings]

    # Changing

    def apply(self, dicChange: Change) -> Change:
        """Does one change. A mistake leaves everything as it was. Returns the change, with IDs of what it made."""
        objBefore = self.objNow.copy()
        dicDone = dict(dicChange)
        fncDo = _DO.get(str(dicChange.get("do", "")))
        if fncDo is None:
            raise SaveError("This change is not known.")
        try:
            fncDo(self, dicDone)
        except (KeyError, TypeError, ValueError, TagError) as excWhy:
            self.objNow = objBefore
            raise SaveError(f"This cannot be changed. {excWhy}") from excWhy
        except SaveError:
            self.objNow = objBefore
            raise
        self._lstBefore.append(objBefore)
        self.lstChanges.append(dicDone)
        return dicDone

    def take_back(self) -> None:
        """Takes the last change back."""
        if self.lstChanges:
            self.lstChanges.pop()
            self.objNow = self._lstBefore.pop()

    def _pal(self, strId: str) -> Being:
        """A Pal somebody means."""
        objPal = self.objNow.dicBeings.get(strId)
        if objPal is None or objPal.blnPerson:
            raise SaveError("This Pal is not in the world any more.")
        return objPal

    def _apart(self, objBeing: Being) -> tuple[Fields, bytes]:
        """Somebody's values, and what stands after them."""
        if objBeing.bytNew:
            bytRaw: bytes | bytearray = objBeing.bytNew
            intFrom, intTo = 0, len(bytRaw)
        else:
            bytRaw = self.objSave.bytData
            assert objBeing.objRaw is not None
            intFrom, intTo = raw_bytes(objBeing.objRaw)
        dicTop, intNext = values.take_apart(bytRaw, intFrom, intTo)
        return dicTop, bytes(bytRaw[intNext:intTo])

    def _rewrite(self, objBeing: Being, fncChange: Callable[[Fields], None], strGroup: str = "") -> Being:
        """Changes somebody's values, and shows the new ones."""
        dicTop, bytTail = self._apart(objBeing)
        fncChange(dicTop[_SELF].varData)
        if strGroup:
            bytTail = bytTail[:4] + id_bytes(strGroup) + bytTail[4 + ID_SIZE :]
        bytNew = values.write_fields(dicTop) + bytTail
        objNew = replace(
            _being(objBeing.strId, bytNew, 0, len(bytNew)),
            strPlayer=objBeing.strPlayer,
            intStart=objBeing.intStart,
            intEnd=objBeing.intEnd,
            objRaw=objBeing.objRaw,
            bytNew=bytNew,
            strLike=objBeing.strLike,
        )
        self.objNow.dicBeings[objBeing.strId] = objNew
        return objNew

    def _change_pal(self, dicDone: Change) -> None:
        """Changes one Pal, or the same thing about many."""
        for strId in dicDone.get("ids") or [dicDone["id"]]:
            self._rewrite(self._pal(strId), lambda dicSelf: beings.change(dicSelf, dicDone["set"]))

    def _change_player(self, dicDone: Change) -> None:
        """Changes a player. Some of it is in the world, some in the player's own file."""
        strId, dicSet = dicDone["id"], dict(dicDone["set"])
        objFolk = self.objNow.dicFolks.get(strId)
        dicPoints = {strName: dicSet.pop(strName) for strName in _POINTS if strName in dicSet}
        if dicPoints:
            if objFolk is None:
                raise SaveError("This player has no file of their own.")
            dicPoints = {
                strName: beings.whole(varValue, 0, _MOST_POINTS, "The number of points")
                for strName, varValue in dicPoints.items()
            }
            self.objNow.dicFolks[strId] = replace(objFolk, dicPoints=objFolk.dicPoints | dicPoints)
        if dicSet:
            self._rewrite(self.body(strId), lambda dicSelf: beings.change(dicSelf, dicSet))

    def body(self, strPlayer: str) -> Being:
        """A player's own character."""
        for objOne in self.objNow.dicBeings.values():
            if objOne.blnPerson and objOne.strPlayer == strPlayer:
                return objOne
        raise SaveError("This player has no character in the world.")

    def _home(self, strBox: str) -> tuple[str, str]:
        """Whose box it is: the player's ID, or none for a base, and the guild's ID."""
        for objFolk in self.objNow.dicFolks.values():
            if strBox in {objFolk.strTeam, objFolk.strPalbox}:
                return objFolk.strId, self.body(objFolk.strId).strGroup
        for objBase in self.lstBases:
            if objBase.strBox == strBox:
                return "", objBase.strGroup
        raise SaveError("Nobody knows whose box this is.")

    def _stand(self, objPal: Being, strBox: str, intPlace: int | None) -> Being:
        """Puts a Pal into a box. In somebody else's box it becomes theirs."""
        objBox = self.objNow.dicBoxes[strBox]
        intPlace = objBox.free() if intPlace is None else intPlace
        self.objNow.dicBoxes[strBox] = objBox.put(intPlace, objPal.strId)
        strOwner, strGroup = self._home(strBox)

        def move(dicSelf: Fields) -> None:
            """Writes the new place, and the new owner."""
            strSlot = "SlotID" if "SlotID" in dicSelf else "SlotId"
            dicSelf[strSlot] = values.group(
                "PalCharacterSlotId",
                {
                    "ContainerId": values.group("PalContainerId", {"ID": values.an_id(id_bytes(strBox))}),
                    "SlotIndex": values.number(intPlace),
                },
            )
            if strOwner:
                _give(dicSelf, id_bytes(strOwner))
            else:
                # A Pal in a base belongs to the guild.
                for strName in ("OwnerPlayerUId", "OwnedTime"):
                    dicSelf.pop(strName, None)

        return self._rewrite(objPal, move, strGroup)

    def _move(self, dicDone: Change) -> None:
        """Moves Pals to another box."""
        lstIds = dicDone.get("ids") or [dicDone["id"]]
        for strId in lstIds:
            objPal = self._pal(strId)
            if objPal.strBox in self.objNow.dicBoxes:
                self.objNow.dicBoxes[objPal.strBox] = self.objNow.dicBoxes[objPal.strBox].without(strId)
            self._stand(objPal, dicDone["to"], dicDone.get("place") if len(lstIds) == 1 else None)

    def _clone(self, dicDone: Change) -> None:
        """Copies a Pal, once or more often, to its own box or another one."""
        objPal = self._pal(dicDone["id"])
        intTimes = beings.whole(dicDone.get("times", 1), 1, _MOST_CLONES, "The number of copies")
        # The IDs stay the same when the change is done again on a newer world.
        lstMade = dicDone.setdefault("made", [id_text(uuid4().bytes) for _ in range(intTimes)])
        for strId in lstMade:
            self._born(objPal, strId, dicDone.get("to") or objPal.strBox)

    def _born(self, objLike: Being, strId: str, strBox: str, bytSelf: bytes = b"", intPlace: int | None = None) -> Being:
        """A new Pal that is the same as another one, or has the values of ``bytSelf``."""
        if strId in self.objNow.dicBeings:
            raise SaveError("This Pal is there already.")
        dicTop, bytTail = self._apart(objLike)
        bytRaw = (bytSelf or values.write_fields(dicTop)) + bytTail
        objNew = replace(
            objLike,
            strId=strId,
            bytNew=bytRaw,
            intStart=-1,
            intEnd=-1,
            objRaw=None,
            strLike=objLike.strLike or objLike.strId,
        )
        return self._stand(objNew, strBox, intPlace)

    def _any_pal(self) -> Being:
        """Some Pal, to see how this world writes one."""
        objLike = next((objOne for objOne in self.objFirst.dicBeings.values() if not objOne.blnPerson), None)
        if objLike is None:
            raise SaveError("Nobody in this world has a Pal yet. Catch one first.")
        return objLike

    def _add(self, dicDone: Change) -> None:
        """A new Pal. It begins as a bare one, and gets what somebody wished for."""
        objLike = self._any_pal()
        dicSet = {"level": 1, "gender": "Female", "heal": True} | dicDone["set"]
        strId = dicDone.setdefault("made", [id_text(uuid4().bytes)])[0]
        # Whoever is copied may have been removed since. The save still has it.
        objNew = self._born(objLike, strId, dicDone["to"])

        def fresh(dicSelf: Fields) -> None:
            """Takes away everything that belonged to the other Pal."""
            for strName in dicSelf.keys() - _FOR_ALL:
                del dicSelf[strName]
            for strName in ("SkinName", "SkinAppliedCharacterId"):
                dicSelf.pop(strName, None)
            dicSelf["CharacterID"] = values.name(str(dicSet["kind"]))
            beings.change(dicSelf, dicSet)

        self._rewrite(objNew, fresh)

    def _bring(self, dicDone: Change) -> None:
        """Several new Pals at once, from a file. All of them, or none."""
        beings.whole(len(dicDone["pals"]), 1, palfile.MOST, "The number of Pals")
        lstMade = dicDone.setdefault("made", [id_text(uuid4().bytes) for _dicPal in dicDone["pals"]])
        for strId, dicPal in zip(lstMade, dicDone["pals"], strict=True):
            self._add({"set": dicPal, "to": dicDone["to"], "made": [strId]})

    def _recall(self, dicDone: Change) -> None:
        """Brings a player back as an older copy of the world has them. Says how much had no room."""
        strId = dicDone["id"]
        objFolk, objBody = self.objNow.dicFolks.get(strId), self.body(strId)
        if objFolk is None:
            raise SaveError("This player has no file of their own.")
        dicDone["left"] = 0
        if bytBody := dicDone.get("body"):

            def become(dicSelf: Fields) -> None:
                """Takes over everything about the character."""
                dicNew = recall.merged(dicSelf, recall.fields_in(bytBody)[_SELF].varData)
                dicSelf.clear()
                dicSelf.update(dicNew)

            self._rewrite(objBody, become)
            dicNow = _file_values(open_file(self.dicFiles[strId]))[1]
            dicSelf = recall.merged(dicNow, recall.fields_in(dicDone["file"]))
            objFolk = replace(_folk(strId, dicSelf), bytSelf=values.write_fields(dicSelf))
            self.objNow.dicFolks[strId] = objFolk
        for strPal, blnTeam, intPlace, bytPal in dicDone.get("pals", ()):
            # One that lives in a base now, or with somebody else, is not lost.
            if strPal not in self.objNow.dicBeings:
                dicDone["left"] += not self._return_pal(objFolk, strPal, blnTeam, intPlace, bytPal)
        if "bags" in dicDone:
            dicDone["left"] += self._return_items(objFolk, dicDone["bags"])

    def _return_pal(self, objFolk: Folk, strPal: str, blnTeam: bool, intPlace: int, bytPal: bytes) -> bool:
        """Puts a lost Pal where it was, or into the Palbox when somebody is there now. Says if there was room."""
        dicBoxes = self.objNow.dicBoxes
        for strBox, varPlace in ((objFolk.strTeam if blnTeam else objFolk.strPalbox, intPlace), (objFolk.strPalbox, None)):
            objBox = dicBoxes[strBox]
            blnRoom = len(objBox.dicPlaces) < objBox.intSize
            if blnRoom and (varPlace is None or (varPlace < objBox.intSize and varPlace not in objBox.dicPlaces)):
                objPal = self._born(self._any_pal(), strPal, strBox, bytPal, varPlace)
                self._rewrite(objPal, self._without_lost_bag)
                return True
        return False

    def _without_lost_bag(self, dicSelf: Fields) -> None:
        """What a Pal wore is a small store of its own. When that is gone, the game makes a new one."""
        dicBag = beings.get(dicSelf, "EquipItemContainerId", {})
        if dicBag and id_text(beings.get(dicBag, "ID", NOBODY)) not in self.objNow.dicStores:
            del dicSelf["EquipItemContainerId"]

    def _return_items(self, objFolk: Folk, dicBags: dict[str, list[Any]]) -> int:
        """Makes the bags what they were. Says how many stacks had no room."""
        dicStores, dicThings, intLeft = self.objNow.dicStores, self.objNow.dicThings, 0
        dicOwn = {strBag: strId for strBag, strId in objFolk.dicBags.items() if strBag in dicBags and strId in dicStores}
        for strId in dicOwn.values():
            for objStack in dicStores[strId].dicStacks.values():
                dicThings.pop(objStack.strThing, None)
            dicStores[strId] = replace(dicStores[strId], dicStacks={})
        blnNew = goods.THINGS in self._dicParts and goods.takes_new(self.objSave.bytData, self._dicParts[goods.THINGS])
        for strBag, strId in dicOwn.items():
            for intPlace, strItem, intCount, strThing, objThing in dicBags[strBag]:
                # A weapon that lies in a chest now is not lost, and one without its entry cannot be written.
                if strThing != _NO_ID and (objThing is None or strThing in dicThings):
                    continue
                if objThing is not None and strThing not in self.objFirst.dicThings and not blnNew:
                    raise SaveError("This world is from an older Palworld. Let the server save it once first.")
                objStore = dicStores[strId]
                if len(objStore.dicStacks) >= objStore.intSize:
                    intLeft += 1
                    continue
                if intPlace >= objStore.intSize or intPlace in objStore.dicStacks:
                    intPlace = objStore.free()
                dicStores[strId] = objStore.put(intPlace, Stack(strItem, intCount, strThing))
                if objThing is not None:
                    dicThings[strThing] = objThing
        return intLeft

    # For another world

    def raw_of(self, objBeing: Being) -> bytes:
        """Somebody's values as bytes, without what belongs to this world only."""
        return values.write_fields(self._apart(objBeing)[0])

    def raw_file(self, strPlayer: str) -> bytes:
        """The values of a player's own file as bytes."""
        return values.write_fields(_file_values(open_file(self.dicFiles[strPlayer]))[1])

    def things(self) -> dict[str, Thing]:
        """All weapons, armors and eggs with their whole entries."""
        objList = self._dicParts.get(goods.THINGS)
        return goods.read_things(self.objSave.bytData, objList, blnWhole=True) if objList else {}

    def _remove(self, dicDone: Change) -> None:
        """Takes Pals out of the world."""
        for strId in dicDone.get("ids") or [dicDone["id"]]:
            objPal = self._pal(strId)
            del self.objNow.dicBeings[strId]
            if objPal.strBox in self.objNow.dicBoxes:
                self.objNow.dicBoxes[objPal.strBox] = self.objNow.dicBoxes[objPal.strBox].without(strId)

    def _item(self, dicDone: Change) -> None:
        """Puts an item into a place, changes how many there are, or empties the place."""
        objStore = self.objNow.dicStores[dicDone["in"]]
        intPlace = dicDone.get("place")
        intPlace = objStore.free() if intPlace is None else beings.whole(intPlace, 0, objStore.intSize - 1, "The place")
        objOld = objStore.dicStacks.get(intPlace)
        intCount = beings.whole(dicDone.get("count", 1), 0, goods.MOST_STACK, "The number")
        strItem = dicDone.get("item") or (objOld.strItem if objOld else "")
        if intCount and objOld and objOld.strItem == strItem:
            if objOld.strThing != _NO_ID and intCount != 1:
                raise SaveError("This item does not stack.")
            self.objNow.dicStores[objStore.strId] = objStore.put(intPlace, replace(objOld, intCount=intCount))
            return
        if objOld:
            self.objNow.dicThings.pop(objOld.strThing, None)
        objStack: Stack | None = None
        if intCount:
            objStack, objThing = goods.make(strItem, intCount, dicDone.get("made", ""))
            if objThing:
                if not goods.takes_new(self.objSave.bytData, self._dicParts[goods.THINGS]):
                    raise SaveError("This world is from an older Palworld. Let the server save it once first.")
                dicDone["made"] = objStack.strThing
                self.objNow.dicThings[objStack.strThing] = objThing
        self.objNow.dicStores[objStore.strId] = objStore.put(intPlace, objStack)

    def _repair(self, dicDone: Change) -> None:
        """Makes worn things as good as new: everything in one store."""
        for objStack in self.objNow.dicStores[dicDone["in"]].dicStacks.values():
            objThing = self.objNow.dicThings.get(objStack.strThing)
            dblNew = float(goods.item_of(objStack.strItem).get("lasts", 0))
            if objThing and objThing.strForm != "egg" and objThing.dblWear < dblNew:
                self.objNow.dicThings[objStack.strThing] = replace(objThing, dblWear=dblNew)

    def _guild(self, dicDone: Change) -> None:
        """Changes the name, the leader or the level of a guild."""
        self.objNow.dicGuilds[dicDone["id"]] = guilds.change(self.objNow.dicGuilds[dicDone["id"]], dicDone["set"])

    # Writing

    def _splice_beings(self, objSplice: Splice) -> None:
        """Changed, removed and new players and Pals."""
        objMap = self._dicParts[_CHARACTERS]
        lstSizes = around(self._objWorld, objMap)
        dicFirst, dicNow = self.objFirst.dicBeings, self.objNow.dicBeings
        for strId, objOld in dicFirst.items():
            objNew = dicNow.get(strId)
            if objNew is None:
                objSplice.put(objOld.intStart, objOld.intEnd, b"", lstSizes)
                objSplice.count(objMap.intAt + 4, -1)
            elif objNew.bytNew:
                assert objOld.objRaw is not None
                objSplice.put(*raw_bytes(objOld.objRaw), objNew.bytNew, (*lstSizes, *hidden(objOld.objRaw)))
        intEnd = objMap.intAt + objMap.intSize
        for strId, objNew in dicNow.items():
            if strId not in dicFirst:
                objSplice.put(intEnd, intEnd, self._pair(objNew), lstSizes)
                objSplice.count(objMap.intAt + 4, 1)

    def _pair(self, objNew: Being) -> bytes:
        """The label and the values of a new Pal, in the way this world writes them."""
        objLike = self.objFirst.dicBeings[objNew.strLike]
        bytData = self.objSave.bytData
        dicKey, intAt = values.take_apart(bytData, objLike.intStart, objLike.intEnd)
        dicValue, _intNext = values.take_apart(bytData, intAt, objLike.intEnd)
        dicKey["InstanceId"].varData = id_bytes(objNew.strId)
        dicValue["RawData"].varData = objNew.bytNew
        return values.write_fields(dicKey) + values.write_fields(dicValue)

    def _splice_groups(self, objSplice: Splice) -> None:
        """Every guild has a list of its players and Pals. New ones are added, lost ones taken out."""
        dicFirst, dicNow = self.objFirst.dicBeings, self.objNow.dicBeings
        dicOut: dict[str, set[str]] = {}
        dicIn: dict[str, list[Being]] = {}
        for strId in dicFirst.keys() | dicNow.keys():
            objOld, objNew = dicFirst.get(strId), dicNow.get(strId)
            if objOld and objNew and objOld.strGroup == objNew.strGroup:
                continue
            if objOld:
                dicOut.setdefault(objOld.strGroup, set()).add(strId)
            if objNew:
                dicIn.setdefault(objNew.strGroup, []).append(objNew)
        if not dicOut and not dicIn:
            return
        bytData, objMap = objSplice.bytData, self._dicParts[_GROUPS]
        intCount, intAt, intEnd = map_start(bytData, objMap)
        for _ in range(intCount):
            strGroup = id_text(id_at(bytData, intAt))
            dicGroup, intAt = list_end(bytData, intAt + ID_SIZE, intEnd)
            if strGroup in dicOut or strGroup in dicIn:
                objRaw = dicGroup["RawData"]
                lstSizes = (*around(self._objWorld, objMap), *hidden(objRaw))
                _strName, intNumber = values.text_at(bytData, raw_bytes(objRaw)[0] + ID_SIZE)
                intOne = intNumber + 4
                for _intMember in range(number_at(bytData, intNumber)):
                    if id_text(id_at(bytData, intOne + ID_SIZE)) in dicOut.get(strGroup, ()):
                        objSplice.put(intOne, intOne + 2 * ID_SIZE, b"", lstSizes)
                        objSplice.count(intNumber, -1)
                    intOne += 2 * ID_SIZE
                for objNew in sorted(dicIn.pop(strGroup, []), key=lambda objOne: objOne.strId):
                    bytPair = id_bytes(objNew.strPlayer) + id_bytes(objNew.strId)
                    objSplice.put(intOne, intOne, bytPair, lstSizes)
                    objSplice.count(intNumber, 1)
        if dicIn:
            raise SaveError("The guild this Pal would belong to is not in the world.")

    def written(self) -> bytearray:
        """The world with all changes in it."""
        objSplice, dicParts = Splice(self.objSave.bytData), self._dicParts
        objFirst, objNow = self.objFirst, self.objNow
        self._splice_beings(objSplice)
        self._splice_groups(objSplice)
        guilds.write(objSplice, objFirst.dicGuilds, objNow.dicGuilds)
        if boxes.PART in dicParts:
            dicPlayers = {strId: objOne.strPlayer for strId, objOne in objNow.dicBeings.items()}
            boxes.write(objSplice, self._objWorld, dicParts[boxes.PART], objFirst.dicBoxes, objNow.dicBoxes, dicPlayers)
        if goods.PART in dicParts:
            goods.write(objSplice, self._objWorld, dicParts[goods.PART], objFirst.dicStores, objNow.dicStores)
        if goods.THINGS in dicParts:
            goods.write_things(objSplice, self._objWorld, dicParts[goods.THINGS], objFirst.dicThings, objNow.dicThings)
        return objSplice.done()

    def _prove(self, pthNew: Path) -> None:
        """Reads the changed world again. It has to say what was wished for, and nothing else may be different."""
        objAgain = WorldEdit(pthNew)
        objSeen, objWanted = objAgain.objNow, self.objNow
        blnSame = (
            {strId: objOne.dicShown for strId, objOne in objSeen.dicBeings.items()}
            == {strId: objOne.dicShown for strId, objOne in objWanted.dicBeings.items()}
            and {strId: objOne.dicPlaces for strId, objOne in objSeen.dicBoxes.items()}
            == {strId: objOne.dicPlaces for strId, objOne in objWanted.dicBoxes.items()}
            and {strId: objOne.dicStacks for strId, objOne in objSeen.dicStores.items()}
            == {strId: objOne.dicStacks for strId, objOne in objWanted.dicStores.items()}
            and objSeen.dicThings.keys() == objWanted.dicThings.keys()
            and objSeen.dicFolks == objWanted.dicFolks
            and objSeen.dicGuilds == objWanted.dicGuilds
        )
        if not blnSame:
            raise SaveError("The changed world does not say what was wished for, so it was not kept.")
        for strPart, objOld in self._dicParts.items():
            objNew = objAgain._dicParts.get(strPart)
            if strPart in _TOUCHED or objNew is None:
                continue
            bytOld = self.objSave.bytData[objOld.intAt : objOld.intAt + objOld.intSize]
            if objAgain.objSave.bytData[objNew.intAt : objNew.intAt + objNew.intSize] != bytOld:
                raise SaveError("Something else in the world would have changed, so it was not kept.")
        for strId, objBeing in self.objNow.dicBeings.items():
            objOther = objAgain.objNow.dicBeings[strId]
            if not objBeing.bytNew:
                bytOld = self.objSave.bytData[objBeing.intStart : objBeing.intEnd]
                if objAgain.objSave.bytData[objOther.intStart : objOther.intEnd] != bytOld:
                    raise SaveError("Somebody nobody touched would have changed, so it was not kept.")

    def write(self, pthTo: Path) -> None:
        """Writes the changed world into a folder that already holds a copy of it, and proves it."""
        SaveFile(self.written(), "none").write(pthTo / LEVEL)
        for strId, objFolk in self.objNow.dicFolks.items():
            if objFolk != self.objFirst.dicFolks[strId]:
                _write_folk(self.dicFiles[strId], objFolk, pthTo / "Players" / self.dicFiles[strId].name)
        self._prove(pthTo)


# Everybody has these, so a new Pal keeps the form this world writes them in.
_FOR_ALL = {
    *("CharacterID", "Gender", "Level", "Exp", "Hp", "HP", "FullStomach", "SlotId", "SlotID", "OwnedTime"),
    *("OwnerPlayerUId", "OldOwnerPlayerUIds", "GotStatusPointList", "GotExStatusPointList", "MaxHP"),
    *("CraftSpeed", "DecreaseFullStomachRates", "CraftSpeedRates", "LastJumpedLocation"),
}
_TOUCHED = {_CHARACTERS, _GROUPS, boxes.PART, goods.PART, goods.THINGS}
_DO: dict[str, Callable[[WorldEdit, Change], None]] = {
    "pal": WorldEdit._change_pal,
    "player": WorldEdit._change_player,
    "move": WorldEdit._move,
    "clone": WorldEdit._clone,
    "add": WorldEdit._add,
    "bring": WorldEdit._bring,
    "recall": WorldEdit._recall,
    "remove": WorldEdit._remove,
    "item": WorldEdit._item,
    "repair": WorldEdit._repair,
    "guild": WorldEdit._guild,
}


def _give(dicSelf: Fields, bytOwner: bytes) -> None:
    """Makes a Pal somebody's. The one before is remembered, as the game does."""
    bytBefore = beings.get(dicSelf, "OwnerPlayerUId", NOBODY)
    beings.put(dicSelf, "OwnerPlayerUId", values.an_id(bytOwner))
    lstBefore = list(beings.get(dicSelf, "OldOwnerPlayerUIds", []))
    if bytBefore != bytOwner or bytOwner not in lstBefore:
        lstAll = list(dict.fromkeys([*lstBefore, bytOwner]))
        strList = "OldOwnerPlayerUIds"
        dicSelf[strList] = values.groups(strList, "Guid", lstAll)


# A player's own file


def _file_values(objFile: SaveFile) -> tuple[Tag, Fields]:
    """The place of a player's values, and the values."""
    _strClass, intAt = read_header(objFile.bytData)
    objTag = tag_map(objFile.bytData, intAt, len(objFile.bytData))["SaveData"]
    return objTag, values.read_fields(objFile.bytData, objTag.intAt, objTag.intAt + objTag.intSize)[0]


def _folk(strId: str, dicSelf: Fields) -> Folk:
    """A player, from their own file."""

    def box(dicFrom: Fields, strName: str) -> str:
        """The ID of a box."""
        return id_text(beings.get(beings.get(dicFrom, strName, {}), "ID", NOBODY))

    dicBags = beings.get(dicSelf, "InventoryInfo") or beings.get(dicSelf, "inventoryInfo") or {}
    return Folk(
        strId,
        box(dicSelf, "OtomoCharacterContainerId"),
        box(dicSelf, "PalStorageContainerId"),
        {strName: box(dicBags, strGame) for strName, strGame in BAGS.items() if strGame in dicBags},
        {strName: beings.get(dicSelf, strGame, 0) for strName, strGame in _POINTS.items()},
        list(beings.get(dicSelf, "UnlockedRecipeTechnologyNames", [])),
    )


def _write_folk(pthFrom: Path, objFolk: Folk, pthTo: Path) -> None:
    """Puts a player's changes into their own file."""
    objFile = open_file(pthFrom)
    objTag, _dicSeen = _file_values(objFile)
    intEnd = objTag.intAt + objTag.intSize
    dicSelf, intNext = values.take_apart(objFile.bytData, objTag.intAt, intEnd)
    if objFolk.bytSelf:
        dicSelf = recall.fields_in(objFolk.bytSelf)
    for strName, strGame in _POINTS.items():
        if objFolk.dicPoints[strName] != beings.get(dicSelf, strGame, 0):
            beings.put(dicSelf, strGame, values.number(objFolk.dicPoints[strName]))
    objSplice = Splice(objFile.bytData)
    objSplice.put(objTag.intAt, intNext, values.write_fields(dicSelf), around(objTag))
    SaveFile(objSplice.done(), "none").write(pthTo)
