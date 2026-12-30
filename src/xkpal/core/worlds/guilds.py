"""The guilds of a world as the save editor changes them: the name, the leader, and the level of the bases."""

from __future__ import annotations

import struct
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import Any

from xkpal.core.worlds import values
from xkpal.core.worlds.beings import whole
from xkpal.core.worlds.groups import GUILD, Group, read_group
from xkpal.core.worlds.savefile import SaveError
from xkpal.core.worlds.splice import Size, Splice, around, hidden
from xkpal.core.worlds.tags import (
    ID_SIZE,
    Tag,
    TagError,
    id_at,
    id_bytes,
    id_text,
    list_end,
    map_start,
    number_at,
    raw_bytes,
    value,
)

# The game allows 35 today. A world that has more keeps it.
MOST_LEVEL = 35
_MOST_NAME = 32
# How the save writes the role of a leader, and of the one below.
_LEADER, _DEPUTY = 1, 2
_NUMBER = struct.Struct("<i")


@dataclass(frozen=True, slots=True)
class Guild:
    """One guild."""

    strId: str
    strName: str
    strLeader: str
    intLevel: int
    # Everybody in it: the ID, and the name the guild knows.
    tupMembers: tuple[tuple[str, str], ...]
    # Where its parts are in the save, and which sizes grow with it.
    objAt: Group = field(compare=False, repr=False)
    lstSizes: tuple[Size, ...] = field(compare=False, repr=False)


def read(bytData: bytes | bytearray, objWorld: Tag, objMap: Tag) -> dict[str, Guild]:
    """All guilds that can be read. One in a layout nobody knows yet is left out, and so never changed."""
    dicGuilds = {}
    intCount, intAt, intEnd = map_start(bytData, objMap)
    for _ in range(intCount):
        strId = id_text(id_at(bytData, intAt))
        dicGroup, intAt = list_end(bytData, intAt + ID_SIZE, intEnd)
        if value(bytData, dicGroup["GroupType"]) != GUILD:
            continue
        objRaw = dicGroup["RawData"]
        try:
            objGroup = read_group(bytData, GUILD, *raw_bytes(objRaw))
        except TagError:
            continue
        dicGuilds[strId] = Guild(
            strId,
            objGroup.strName,
            id_text(objGroup.bytLeader),
            number_at(bytData, objGroup.intLevelAt),
            tuple((id_text(objOne.bytId), objOne.strName) for objOne in objGroup.lstMembers),
            objGroup,
            (*around(objWorld, objMap), *hidden(objRaw)),
        )
    return dicGuilds


def change(objGuild: Guild, dicWanted: Any) -> Guild:
    """The same guild with something else about it. A browser can send anything."""
    if not isinstance(dicWanted, dict) or not dicWanted:
        raise SaveError("Nothing was changed.")
    for strName, varValue in dicWanted.items():
        if strName == "name" and isinstance(varValue, str):
            strShown = " ".join(varValue.split())
            if not strShown or len(strShown) > _MOST_NAME or not strShown.isprintable():
                raise SaveError(f"The name of a guild has 1 to {_MOST_NAME} letters.")
            objGuild = replace(objGuild, strName=strShown)
        elif strName == "leader":
            if varValue not in dict(objGuild.tupMembers):
                raise SaveError("Only a member can lead a guild.")
            objGuild = replace(objGuild, strLeader=varValue)
        elif strName == "level":
            intMost = max(MOST_LEVEL, objGuild.intLevel)
            objGuild = replace(objGuild, intLevel=whole(varValue, 1, intMost, "The level"))
        else:
            raise SaveError(f"{strName} cannot be changed.")
    return objGuild


def write(objSplice: Splice, dicOld: Mapping[str, Guild], dicNew: Mapping[str, Guild]) -> None:
    """Puts what changed into the save. Everything else about a guild stays as it is."""
    for strId, objNew in dicNew.items():
        objOld, objAt, lstSizes = dicOld[strId], objNew.objAt, objNew.lstSizes
        if objNew.strName != objOld.strName:
            _strName, intEnd = values.text_at(objSplice.bytData, objAt.intNameAt)
            objSplice.put(objAt.intNameAt, intEnd, values.text(objNew.strName), lstSizes)
        if objNew.intLevel != objOld.intLevel:
            objSplice.put(objAt.intLevelAt, objAt.intLevelAt + _NUMBER.size, _NUMBER.pack(objNew.intLevel), lstSizes)
        if objNew.strLeader == objOld.strLeader:
            continue
        objSplice.put(objAt.intLeaderAt, objAt.intLeaderAt + ID_SIZE, id_bytes(objNew.strLeader), lstSizes)
        dicRoles = {objOld.strLeader: _DEPUTY, objNew.strLeader: _LEADER}
        for objMember in objAt.lstMembers:
            if objMember.intRoleAt >= 0 and (intRole := dicRoles.get(id_text(objMember.bytId))):
                objSplice.put(objMember.intRoleAt, objMember.intRoleAt + 1, bytes([intRole]), lstSizes)
