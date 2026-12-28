"""Where Pals are kept: a player's team, a Palbox, a base. The save calls each of them a container."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Self

from xkpal.core.worlds import values
from xkpal.core.worlds.savefile import SaveError
from xkpal.core.worlds.splice import Splice, around
from xkpal.core.worlds.tags import ID_SIZE, NOBODY, Tag, id_bytes, id_text, map_start
from xkpal.core.worlds.values import Fields

PART = "CharacterContainerSaveData"
# After the two IDs, a place says which kinds of Pals may stand there. Zeros mean all.
_EMPTY = id_text(NOBODY)


@dataclass(frozen=True, slots=True)
class Box:
    """One box, and who is in it."""

    strId: str
    intSize: int = 0
    # Place by place, the ID of the Pal there.
    dicPlaces: dict[int, str] = field(default_factory=dict)
    # Where its values are in the save.
    intStart: int = 0
    intEnd: int = 0

    def free(self) -> int:
        """The first place nobody is in."""
        intPlace = next((intOne for intOne in range(self.intSize) if intOne not in self.dicPlaces), -1)
        if intPlace < 0:
            raise SaveError("There is no room left.")
        return intPlace

    def put(self, intPlace: int, strBeing: str) -> Self:
        """The same box with somebody in a place."""
        if not 0 <= intPlace < self.intSize or intPlace in self.dicPlaces:
            raise SaveError("This place is taken or not there.")
        return replace(self, dicPlaces=self.dicPlaces | {intPlace: strBeing})

    def without(self, strBeing: str) -> Self:
        """The same box without somebody."""
        return replace(
            self, dicPlaces={intPlace: strOne for intPlace, strOne in self.dicPlaces.items() if strOne != strBeing}
        )


def _at(dicSlot: Fields, intPosition: int) -> tuple[int, str]:
    """The place, and the ID of who is there. Worlds from before 2025 list every place, so they do not name it."""
    bytRaw = dicSlot["RawData"].varData
    intPlace = dicSlot["SlotIndex"].varData if "SlotIndex" in dicSlot else intPosition
    return intPlace, id_text(bytRaw[ID_SIZE : 2 * ID_SIZE])


def read(bytData: bytes | bytearray, objMap: Tag) -> dict[str, Box]:
    """All boxes in a world."""
    dicBoxes = {}
    intCount, intAt, intEnd = map_start(bytData, objMap)
    for _ in range(intCount):
        dicKey, intAt = values.read_fields(bytData, intAt, intEnd)
        intStart = intAt
        dicValue, intAt = values.read_fields(bytData, intAt, intEnd)
        lstSlots = dicValue["Slots"].varData
        dicPlaces = dict(_at(dicSlot, intPosition) for intPosition, dicSlot in enumerate(lstSlots))
        strId = id_text(dicKey["ID"].varData)
        dicBoxes[strId] = Box(
            strId,
            dicValue["SlotNum"].varData if "SlotNum" in dicValue else len(lstSlots),
            {intPlace: strOne for intPlace, strOne in dicPlaces.items() if strOne != _EMPTY},
            intStart,
            intAt,
        )
    return dicBoxes


def write(
    objSplice: Splice,
    objWorld: Tag,
    objMap: Tag,
    dicOld: dict[str, Box],
    dicNew: dict[str, Box],
    dicPlayers: dict[str, str],
) -> None:
    """Puts changed boxes into the save. ``dicPlayers`` says which player's ID stands before each Pal's ID."""
    for strId, objBox in dicNew.items():
        if objBox.dicPlaces == dicOld[strId].dicPlaces:
            continue
        dicValue, _intNext = values.take_apart(objSplice.bytData, objBox.intStart, objBox.intEnd)
        lstSlots = dicValue["Slots"].varData
        dicSlots = {_at(dicSlot, intPosition)[0]: dicSlot for intPosition, dicSlot in enumerate(lstSlots)}
        for intPlace in dicOld[strId].dicPlaces.keys() | objBox.dicPlaces.keys():
            strOne = objBox.dicPlaces.get(intPlace, _EMPTY)
            if strOne == dicOld[strId].dicPlaces.get(intPlace, _EMPTY):
                continue
            if strOne == _EMPTY and "SlotNum" in dicValue:
                del dicSlots[intPlace]
                continue
            dicFrom = dicSlots.get(intPlace) or (lstSlots[0] if lstSlots else _any_slot(objSplice.bytData, dicOld))
            bytRaw = id_bytes(dicPlayers.get(strOne, _EMPTY)) + id_bytes(strOne)
            intTail = len(dicFrom["RawData"].varData) - 2 * ID_SIZE
            dicSlots[intPlace] = dicFrom | {"RawData": replace(dicFrom["RawData"], varData=bytRaw + bytes(intTail))}
            if "SlotIndex" in dicFrom:
                dicSlots[intPlace]["SlotIndex"] = replace(dicFrom["SlotIndex"], varData=intPlace)
        dicValue["Slots"].varData = [dicSlots[intPlace] for intPlace in sorted(dicSlots)]
        objSplice.put(objBox.intStart, objBox.intEnd, values.write_fields(dicValue), around(objWorld, objMap))


def _any_slot(bytData: bytes | bytearray, dicBoxes: dict[str, Box]) -> Fields:
    """A place from any other box, to see how this world writes one."""
    for objBox in dicBoxes.values():
        if objBox.dicPlaces:
            dicValue, _intNext = values.read_fields(bytData, objBox.intStart, objBox.intEnd)
            return dicValue["Slots"].varData[0]
    raise SaveError("Nobody in this world has a Pal yet. Catch one first.")
