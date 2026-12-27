"""Opens a world and says who lives in it."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from xkpal.core.worlds.groups import ALONE, GUILD, Group, read_group
from xkpal.core.worlds.savefile import SaveError, SaveFile, open_file
from xkpal.core.worlds.tags import (
    HOST,
    NOBODY,
    Tag,
    TagError,
    id_at,
    id_text,
    inside,
    list_end,
    map_start,
    raw_bytes,
    read_header,
    tag_map,
    value,
)

LEVEL = "Level.sav"
META = "LevelMeta.sav"
OPTIONS = "WorldOption.sav"
LOCAL = "LocalData.sav"
PLAYERS = "Players"
STORAGE = "_dps"
# The player ID a co-op world gives its host.
HOST_ID = id_text(HOST)


@dataclass(slots=True)
class Someone:
    """One player in a world."""

    strId: str
    strName: str = ""
    intLevel: int = 0
    strGuild: str = ""
    intPals: int = 0
    # The ID of the player's own character in the world.
    bytBody: bytes = b""
    # The player's own file is there. Without it the game makes a new character.
    blnFile: bool = False

    @property
    def blnHost(self) -> bool:
        """Says if this player is the host of a co-op world."""
        return self.strId == HOST_ID

    @property
    def strShown(self) -> str:
        """What to call the player."""
        return self.strName or f"Player {self.strId[:8]}"


@dataclass(slots=True)
class WorldInfo:
    """What is in a world."""

    pthFolder: Path
    strName: str = ""
    intDay: int = 0
    lstPeople: list[Someone] = field(default_factory=list)
    lstGuilds: list[Group] = field(default_factory=list)
    intPals: int = 0

    @property
    def objHost(self) -> Someone | None:
        """The host, if this is a co-op world."""
        return next((objOne for objOne in self.lstPeople if objOne.blnHost), None)

    @property
    def setBodies(self) -> set[bytes]:
        """The IDs of all players' own characters."""
        return {objOne.bytBody for objOne in self.lstPeople if objOne.bytBody}

    def find(self, strId: str) -> Someone | None:
        """One player."""
        return next((objOne for objOne in self.lstPeople if objOne.strId == strId.upper()), None)


def player_files(pthWorld: Path) -> dict[str, Path]:
    """Every player's own file, by the player's ID."""
    return {
        pthFile.stem.upper(): pthFile
        for pthFile in sorted((pthWorld / PLAYERS).glob("*.sav"))
        if len(pthFile.stem) == 32 and not pthFile.stem.endswith(STORAGE)
    }


def storage_file(pthWorld: Path, strId: str) -> Path | None:
    """A player's own extra storage for Pals, if there is one."""
    for pthFile in (pthWorld / PLAYERS).glob(f"*{STORAGE}.sav"):
        if pthFile.stem[: -len(STORAGE)].upper() == strId.upper():
            return pthFile
    return None


def _plain(bytData: bytearray, dicTags: Mapping[str, Tag], strName: str, objElse: object) -> object:
    """A value, or something else when it is not there. The game leaves out what is still at its start."""
    return value(bytData, dicTags[strName]) if strName in dicTags else objElse


def world_tags(bytData: bytearray) -> dict[str, Tag]:
    """The parts of a world."""
    _strClass, intAt = read_header(bytData)
    dicTop = tag_map(bytData, intAt, len(bytData))
    if "worldSaveData" not in dicTop:
        raise SaveError("This file is a save, but not a world.")
    return inside(bytData, dicTop["worldSaveData"])


def _characters(bytData: bytearray, objTag: Tag, objWorld: WorldInfo) -> None:
    """Reads all players, and counts their Pals."""
    dicPals: Counter[bytes] = Counter()
    intCount, intAt, intEnd = map_start(bytData, objTag)
    for _ in range(intCount):
        dicKey, intAt = list_end(bytData, intAt, intEnd)
        dicValue, intAt = list_end(bytData, intAt, intEnd)
        intFrom, intTo = raw_bytes(dicValue["RawData"])
        dicSelf = inside(bytData, tag_map(bytData, intFrom, intTo)["SaveParameter"])
        if _plain(bytData, dicSelf, "IsPlayer", False):
            objWorld.lstPeople.append(
                Someone(
                    id_text(id_at(bytData, dicKey["PlayerUId"].intAt)),
                    str(_plain(bytData, dicSelf, "NickName", "")),
                    int(str(_plain(bytData, dicSelf, "Level", 1))),
                    bytBody=id_at(bytData, dicKey["InstanceId"].intAt),
                )
            )
            continue
        objWorld.intPals += 1
        objOwner = _plain(bytData, dicSelf, "OwnerPlayerUId", NOBODY)
        if isinstance(objOwner, bytes) and objOwner != NOBODY:
            dicPals[objOwner] += 1
    dicByText = {id_text(bytId): intPals for bytId, intPals in dicPals.items()}
    for objOne in objWorld.lstPeople:
        objOne.intPals = dicByText.get(objOne.strId, 0)


def _guilds(bytData: bytearray, objTag: Tag, objWorld: WorldInfo) -> None:
    """Reads all guilds. One that cannot be read is left out."""
    intCount, intAt, intEnd = map_start(bytData, objTag)
    for _ in range(intCount):
        dicTags, intAt = list_end(bytData, intAt + len(NOBODY), intEnd)
        strType = str(value(bytData, dicTags["GroupType"]))
        if strType not in {GUILD, ALONE}:
            continue
        try:
            objGroup = read_group(bytData, strType, *raw_bytes(dicTags["RawData"]))
        except TagError:
            continue
        objWorld.lstGuilds.append(objGroup)
        for objMember in objGroup.lstMembers:
            if objOne := objWorld.find(id_text(objMember.bytId)):
                objOne.strGuild = objGroup.strName
                objOne.strName = objOne.strName or objMember.strName


def _label(objWorld: WorldInfo) -> None:
    """The world's name and day, from the small file the game's own menu reads."""
    try:
        bytData = open_file(objWorld.pthFolder / META).bytData
        _strClass, intAt = read_header(bytData)
        dicSelf = inside(bytData, tag_map(bytData, intAt, len(bytData))["SaveData"])
        objWorld.strName = str(_plain(bytData, dicSelf, "WorldName", ""))
        objWorld.intDay = int(str(_plain(bytData, dicSelf, "InGameDay", 0)))
    except (SaveError, TagError, KeyError, ValueError):
        # The file is only for showing. The world is complete without it.
        return


def read_people(pthWorld: Path, objSave: SaveFile) -> WorldInfo:
    """Says who is in an opened world."""
    objWorld = WorldInfo(pthWorld)
    try:
        dicWorld = world_tags(objSave.bytData)
        if "CharacterSaveParameterMap" in dicWorld:
            _characters(objSave.bytData, dicWorld["CharacterSaveParameterMap"], objWorld)
        if "GroupSaveDataMap" in dicWorld:
            _guilds(objSave.bytData, dicWorld["GroupSaveDataMap"], objWorld)
    except (TagError, KeyError, IndexError) as excWhy:
        raise SaveError(f"The world opens, but its contents are damaged. {excWhy}") from excWhy
    _label(objWorld)
    dicFiles = player_files(pthWorld)
    for objOne in objWorld.lstPeople:
        objOne.blnFile = objOne.strId in dicFiles
    objWorld.lstPeople.sort(key=lambda objOne: (not objOne.blnHost, -objOne.intLevel, objOne.strShown.lower()))
    return objWorld


def look(pthWorld: Path, fncShow: Callable[[float], None] | None = None) -> WorldInfo:
    """Opens a world folder and says who is in it."""
    return read_people(pthWorld, open_file(pthWorld / LEVEL, fncShow))
