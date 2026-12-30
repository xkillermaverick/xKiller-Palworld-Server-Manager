"""Reads one guild out of a world's bytes.

Palworld writes guilds in a layout of its own, not as named values. It changed twice: after the first months of early
access, and in July 2026, when guilds got roles. Nothing in the bytes says which layout it is. So all are tried, newest
first, and only the one that ends exactly at the last byte counts. A guild that fits none is left alone and reported.
"""

from __future__ import annotations

import contextlib
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import partial

from xkpal.core.worlds.tags import ID_SIZE, TagError, id_at, number_at, text_at

_MARKER_SIZE = 60
GUILD = "EPalGroupType::Guild"
ALONE = "EPalGroupType::IndependentGuild"


@dataclass(slots=True)
class Member:
    """One player in a guild."""

    bytId: bytes
    strName: str
    # In the server's own clock: ten million steps a second, from an unknown start.
    intLast: int
    # Where the role stands in the save. Guilds from before July 2026 have none.
    intRoleAt: int = -1


@dataclass(slots=True)
class Group:
    """A guild, or one of the game's own groups."""

    bytId: bytes = b""
    strName: str = ""
    bytLeader: bytes = b""
    intBases: int = 0
    lstMembers: list[Member] = field(default_factory=list)
    # Where a player's ID stands, counted from the start of the save.
    lstPlaces: list[int] = field(default_factory=list)
    # Where the level of its bases, its name and its leader stand.
    intLevelAt: int = -1
    intNameAt: int = -1
    intLeaderAt: int = -1


class _Reader:
    """Reads one thing after the other."""

    def __init__(self, bytData: bytes | bytearray, intAt: int, intEnd: int) -> None:
        """Starts at a place in the save."""
        self.bytData = bytData
        self.intAt = intAt
        self.intEnd = intEnd

    def skip(self, intSize: int) -> int:
        """Steps over some bytes and returns where they start."""
        intStart = self.intAt
        self.intAt += intSize
        if intSize < 0 or self.intAt > self.intEnd:
            raise TagError("A guild ends too early.")
        return intStart

    def number(self) -> int:
        """A whole number."""
        return number_at(self.bytData, self.skip(4))

    def text(self) -> str:
        """A text."""
        strText, self.intAt = text_at(self.bytData, self.intAt)
        self.skip(0)
        return strText

    def each(self, fncOne: Callable[[], object]) -> int:
        """Reads a list: how many, then each of them."""
        intCount = self.number()
        if not 0 <= intCount <= self.intEnd - self.intAt:
            raise TagError("A guild's list is longer than the guild.")
        for _ in range(intCount):
            fncOne()
        return intCount

    def id(self) -> bytes:
        """An ID."""
        return id_at(self.bytData, self.skip(ID_SIZE))


def _members(objReader: _Reader, objGroup: Group, blnRoles: bool) -> None:
    """The leader and the members."""

    def one() -> None:
        """One member."""
        objGroup.lstPlaces.append(objReader.intAt)
        bytId = objReader.id()
        intLast = int.from_bytes(objReader.bytData[objReader.skip(8) : objReader.intAt], "little", signed=True)
        strName = objReader.text()
        objGroup.lstMembers.append(Member(bytId, strName, intLast, objReader.skip(1) if blnRoles else -1))

    objGroup.intLeaderAt = objReader.intAt
    objGroup.lstPlaces.append(objReader.intAt)
    objGroup.bytLeader = objReader.id()
    objReader.each(one)


def _guild(objReader: _Reader, objGroup: Group, blnRoles: bool) -> None:
    """A guild of today, or one from before July 2026, which has no roles."""

    def role() -> None:
        """What one role may do."""
        objReader.skip(1)
        objReader.each(lambda: objReader.skip(1))

    objReader.skip(1 + 4)
    objGroup.intBases = objReader.each(objReader.id)
    objGroup.intLevelAt = objReader.skip(8) + 4
    objReader.each(objReader.id)
    objGroup.intNameAt = objReader.intAt
    objGroup.strName = objReader.text()
    objGroup.lstPlaces.append(objReader.skip(ID_SIZE))
    # The last 16 bytes of a mark on the guild's map say who made it.
    objReader.each(lambda: objGroup.lstPlaces.append(objReader.skip(_MARKER_SIZE) + _MARKER_SIZE - ID_SIZE))
    if blnRoles:
        objReader.each(lambda: objReader.skip(1))
        objReader.skip(4)
    _members(objReader, objGroup, blnRoles)
    if blnRoles:
        objReader.each(role)
    objReader.skip(4)


def _first_guild(objReader: _Reader, objGroup: Group) -> None:
    """A guild from the first months of the game."""
    objReader.skip(1)
    objGroup.intBases = objReader.each(objReader.id)
    objGroup.intLevelAt = objReader.skip(4)
    objReader.each(objReader.id)
    objGroup.intNameAt = objReader.intAt
    objGroup.strName = objReader.text()
    _members(objReader, objGroup, False)


def _alone(objReader: _Reader, objGroup: Group, blnBases: bool) -> None:
    """A player without a guild. The first months of the game also kept a list of bases here."""
    objReader.skip(1)
    if blnBases:
        objGroup.intBases = objReader.each(objReader.id)
    objReader.skip(4)
    objReader.each(objReader.id)
    objGroup.strName = objReader.text()
    objGroup.lstPlaces.append(objReader.intAt)
    objGroup.bytLeader = objReader.id()
    objReader.text()
    intLast = int.from_bytes(objReader.bytData[objReader.skip(8) : objReader.intAt], "little", signed=True)
    objGroup.lstMembers.append(Member(objGroup.bytLeader, objReader.text(), intLast))


_LAYOUTS: dict[str, tuple[Callable[[_Reader, Group], None], ...]] = {
    GUILD: (partial(_guild, blnRoles=True), partial(_guild, blnRoles=False), _first_guild),
    ALONE: (partial(_alone, blnBases=False), partial(_alone, blnBases=True)),
}


def read_group(bytData: bytes | bytearray, strType: str, intAt: int, intEnd: int) -> Group:
    """Reads a group. The game's own groups hold no player outside the list of their characters."""
    objReader = _Reader(bytData, intAt, intEnd)
    bytId = objReader.id()
    objReader.text()
    # Everybody in it, as pairs of a player's ID and a character's. `ids` finds these by the character.
    objReader.each(lambda: objReader.skip(2 * ID_SIZE))
    if strType not in _LAYOUTS:
        return Group(bytId)
    intStart = objReader.intAt
    for fncRead in _LAYOUTS[strType]:
        objReader.intAt, objGroup = intStart, Group(bytId)
        with contextlib.suppress(TagError, UnicodeDecodeError):
            fncRead(objReader, objGroup)
            if objReader.intAt == objReader.intEnd:
                return objGroup
    raise TagError("A guild has a layout this app does not know yet.")
