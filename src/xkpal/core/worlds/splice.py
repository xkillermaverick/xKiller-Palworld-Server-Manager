"""Puts longer or shorter pieces into a save, and corrects every size around them.

A save says of each value how many bytes it takes, and so does everything the value stands in. Whoever makes a piece
longer has to correct all of these, or the game stops reading there. Here the changes are collected first and made
together at the end, so that all places can be given as they are in the save now.
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

from xkpal.core.worlds.tags import Tag, TagError

_LONG, _INT = struct.Struct("<q"), struct.Struct("<i")
# Where a size or a number of items is written, and how.
type Size = tuple[int, struct.Struct]


def around(*lstTags: Tag) -> tuple[Size, ...]:
    """The sizes of the values that a piece stands in, from the outside to the inside."""
    return tuple((objTag.intSizeAt, _LONG) for objTag in lstTags)


def hidden(objTag: Tag) -> tuple[Size, ...]:
    """The sizes of a list of bytes: of the value, and how many bytes there are."""
    return (objTag.intSizeAt, _LONG), (objTag.intAt, _INT)


@dataclass(slots=True)
class Splice:
    """All changes to one save."""

    bytData: bytes | bytearray
    _lstCuts: list[tuple[int, int, bytes]] = field(default_factory=list)
    # By place: how the number is written, and how much is added to it.
    _dicSizes: dict[int, tuple[struct.Struct, int]] = field(default_factory=dict)

    def _grow(self, intAt: int, objFormat: struct.Struct, intMore: int) -> None:
        """Adds to a number that is written somewhere."""
        self._dicSizes[intAt] = objFormat, self._dicSizes.get(intAt, (objFormat, 0))[1] + intMore

    def put(self, intStart: int, intEnd: int, bytNew: bytes, lstSizes: tuple[Size, ...]) -> None:
        """Puts new bytes in place of the old ones. With the same place for start and end, they are added."""
        if bytNew == bytes(self.bytData[intStart:intEnd]):
            return
        self._lstCuts.append((intStart, intEnd, bytNew))
        for intAt, objFormat in lstSizes:
            self._grow(intAt, objFormat, len(bytNew) - (intEnd - intStart))

    def count(self, intAt: int, intMore: int) -> None:
        """Corrects how many items a list or a map has."""
        self._grow(intAt, _INT, intMore)

    def done(self) -> bytearray:
        """The save with all changes in it."""
        bytWork = bytearray(self.bytData)
        for intAt, (objFormat, intMore) in self._dicSizes.items():
            if any(intStart < intAt + objFormat.size and intAt < intEnd for intStart, intEnd, _bytNew in self._lstCuts):
                raise TagError("Two changes are in each other's way.")
            objFormat.pack_into(bytWork, intAt, objFormat.unpack_from(bytWork, intAt)[0] + intMore)
        lstParts, intLast = [], 0
        for intStart, intEnd, bytNew in sorted(self._lstCuts, key=lambda tupOne: tupOne[:2]):
            if intStart < intLast:
                raise TagError("Two changes are in each other's way.")
            lstParts += [bytWork[intLast:intStart], bytNew]
            intLast = intEnd
        return bytearray().join((*lstParts, bytWork[intLast:]))
