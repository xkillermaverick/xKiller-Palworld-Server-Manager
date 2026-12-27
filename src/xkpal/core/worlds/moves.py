"""Moves a world between co-op, a server and the Xbox app, and hands characters from one player to another.

Every job works on a copy in a folder of its own. After the change, the copy is opened again and compared with what it
was: the same people with the new IDs, the same Pals, the same guilds. Only a copy that passes is handed on.
"""

from __future__ import annotations

import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from xkpal.core.files import replace_with_retry
from xkpal.core.worlds import build
from xkpal.core.worlds.ids import Places, as_ids, change_ids, find_places
from xkpal.core.worlds.people import (
    HOST_ID,
    LEVEL,
    LOCAL,
    META,
    OPTIONS,
    PLAYERS,
    STORAGE,
    Someone,
    WorldInfo,
    look,
    player_files,
    read_people,
    storage_file,
)
from xkpal.core.worlds.savefile import SaveError, SaveFile, open_file
from xkpal.core.worlds.tags import TagError, id_at, id_bytes, id_text, inside, read_header, tag_map, value

_META_CLASS = "/Script/Pal.PalWorldBaseInfoSaveGame"
_META_VERSION = 100
# Everything this app understands in a world folder.
KNOWN = {LEVEL, META, LOCAL, OPTIONS, PLAYERS}
# Says how far a job is, from 0 to 1, and what it does.
type Show = Callable[[str, float], None]


@dataclass(slots=True)
class Report:
    """What a job did."""

    # Who moved: the name, the old ID and the new one.
    lstMoved: list[tuple[str, str, str]] = field(default_factory=list)
    intPlaces: int = 0
    intPalsKept: int = 0
    # Things the player should know or do.
    lstNotes: list[str] = field(default_factory=list)


def _silent(_strWhat: str, _dblDone: float) -> None:
    """For callers who do not want to know how far it is."""


def copy_world(pthSource: Path, pthTarget: Path, *, blnWhole: bool = True) -> None:
    """Copies the files of a world, without old copies and leftovers. A repair can also start without the big file."""
    if blnWhole and not (pthSource / LEVEL).is_file():
        raise SaveError("There is no world in this folder.")
    pthTarget.mkdir(parents=True, exist_ok=True)
    for strFile in (LEVEL, META, LOCAL, OPTIONS):
        if (pthSource / strFile).is_file():
            shutil.copy2(pthSource / strFile, pthTarget / strFile)
    for pthFile in (pthSource / PLAYERS).glob("*.sav"):
        (pthTarget / PLAYERS).mkdir(exist_ok=True)
        shutil.copy2(pthFile, pthTarget / PLAYERS / pthFile.name)


def complete(objWorld: WorldInfo, dicMoves: Mapping[str, str]) -> dict[str, str]:
    """Makes sure nobody is lost. When the new ID already has a character, the two trade places."""
    dicAll = {strOld.upper(): strNew.upper() for strOld, strNew in dicMoves.items() if strOld.upper() != strNew.upper()}
    if len(set(dicAll.values())) != len(dicAll):
        raise SaveError("Two players cannot take over the same ID.")
    setThere = {objOne.strId for objOne in objWorld.lstPeople} | set(player_files(objWorld.pthFolder))
    for strOld in dicAll:
        if strOld not in setThere:
            raise SaveError(f"Nobody with the ID {strOld} is in this world.")
    for strNew in [strNew for strNew in dicAll.values() if strNew in setThere and strNew not in dicAll]:
        # Follows the chain back to the one ID that nobody has after the moves.
        strFree = strNew
        dicBack = {strTo: strFrom for strFrom, strTo in dicAll.items()}
        while strFree in dicBack:
            strFree = dicBack[strFree]
        dicAll[strNew] = strFree
    return dicAll


def _own_id(bytData: bytearray) -> str:
    """The ID a player's own file says it belongs to."""
    _strClass, intAt = read_header(bytData)
    dicSelf = inside(bytData, tag_map(bytData, intAt, len(bytData))["SaveData"])
    return id_text(id_at(bytData, dicSelf["PlayerUId"].intAt))


def _change_file(pthFile: Path, dicIds: Mapping[bytes, bytes], setBodies: set[bytes]) -> int:
    """Changes the IDs in one file. A file without any of them is not written."""
    objSave = open_file(pthFile)
    objPlaces = change_ids(objSave.bytData, dicIds, setBodies)
    if objPlaces.dicFound:
        objSave.write(pthFile)
    return len(objPlaces.dicFound)


def _rename(pthWorld: Path, dicMoves: Mapping[str, str]) -> None:
    """Gives the moved players' files their new names. They go through names in between, so two can trade."""
    lstSteps: list[tuple[Path, Path]] = []
    for strOld, strNew in dicMoves.items():
        for pthFile, strEnd in ((player_files(pthWorld).get(strOld), ""), (storage_file(pthWorld, strOld), STORAGE)):
            if pthFile:
                pthBetween = pthFile.with_name(f"moving-{strNew}{strEnd}.tmp")
                replace_with_retry(pthFile, pthBetween)
                lstSteps.append((pthBetween, pthFile.with_name(f"{strNew}{strEnd}.sav")))
    for pthBetween, pthFile in lstSteps:
        replace_with_retry(pthBetween, pthFile)


def _portrait(objOne: Someone, strId: str) -> tuple[str, str, int, int, str, bytes, bool]:
    """What must stay the same about a player."""
    return (strId, objOne.strName, objOne.intLevel, objOne.intPals, objOne.strGuild, objOne.bytBody, objOne.blnFile)


def _prove(objBefore: WorldInfo, dicMoves: Mapping[str, str], objLabels: Places) -> None:
    """Opens the finished copy and compares it with the world it came from."""
    objSave = open_file(objBefore.pthFolder / LEVEL)
    objAfter = read_people(objBefore.pthFolder, objSave)
    setBefore = {_portrait(objOne, dicMoves.get(objOne.strId, objOne.strId)) for objOne in objBefore.lstPeople}
    if setBefore != {_portrait(objOne, objOne.strId) for objOne in objAfter.lstPeople}:
        raise SaveError("The people in the finished copy are not the same as before. Nothing was changed.")
    if objBefore.intPals != objAfter.intPals or len(objBefore.lstGuilds) != len(objAfter.lstGuilds):
        raise SaveError("Pals or guilds are missing in the finished copy. Nothing was changed.")
    # Every Pal carries a label that looks like the host's ID. If one is missing, the game deletes that Pal.
    intLabels = find_places(objSave.bytData, {id_bytes(HOST_ID)}, objAfter.setBodies).intPals
    if intLabels != objLabels.intPals:
        raise SaveError("The labels of some Pals changed in the finished copy. Nothing was changed.")
    for strId in dicMoves.values():
        pthFile = player_files(objBefore.pthFolder).get(strId)
        if pthFile and _own_id(open_file(pthFile).bytData) != strId:
            raise SaveError("A player's file has the wrong ID in it. Nothing was changed.")


def change_people(pthWorld: Path, dicMoves: Mapping[str, str], fncShow: Show = _silent) -> Report:
    """Gives players in a copied world other IDs, with everything they own."""
    fncShow("Opening the world", 0.0)
    objSave = open_file(pthWorld / LEVEL)
    objBefore = read_people(pthWorld, objSave)
    dicAll = complete(objBefore, dicMoves)
    objReport = Report()
    if not dicAll:
        return objReport
    setBodies, dicIds = objBefore.setBodies, as_ids(dicAll)
    try:
        objLabels = find_places(objSave.bytData, {id_bytes(HOST_ID)}, setBodies)
        fncShow("Changing the world", 0.2)
        objReport.intPlaces = len(change_ids(objSave.bytData, dicIds, setBodies).dicFound)
        objReport.intPalsKept = objBefore.intPals
        objSave.write(pthWorld / LEVEL)
        lstFiles = sorted((pthWorld / PLAYERS).glob("*.sav"))
        for intDone, pthFile in enumerate(lstFiles):
            fncShow("Changing the players' files", 0.4 + 0.4 * intDone / len(lstFiles))
            objReport.intPlaces += _change_file(pthFile, dicIds, setBodies)
    except (TagError, KeyError) as excWhy:
        raise SaveError(f"A part of this world cannot be read, so nothing was changed. {excWhy}") from excWhy
    _rename(pthWorld, dicAll)
    fncShow("Checking the result", 0.8)
    _prove(objBefore, dicAll, objLabels)
    for strOld, strNew in dicAll.items():
        objOne = objBefore.find(strOld)
        objReport.lstMoved.append((objOne.strShown if objOne else strOld[:8], strOld, strNew))
        if objOne and not objOne.blnFile:
            objReport.lstNotes.append(
                f"{objOne.strShown} has no file of their own in this world. The game will ask them to make a new character."
            )
    return objReport


def label_world(pthWorld: Path, strName: str = "", strHostId: str = "") -> None:
    """Writes the small file the game's menu reads: the world's name, its host and its day."""
    objWorld = look(pthWorld)
    bytLike = open_file(pthWorld / LEVEL).bytData
    objHost = objWorld.find(strHostId) if strHostId else objWorld.objHost
    lstParts = [build.words("WorldName", strName or objWorld.strName or "Palworld")]
    if objHost:
        lstParts += [build.words("HostPlayerName", objHost.strShown), build.whole("HostPlayerLevel", objHost.intLevel)]
    if objWorld.intDay:
        lstParts.append(build.whole("InGameDay", objWorld.intDay))
    bytData = build.save(
        bytLike, _META_CLASS, _META_VERSION, [build.group("SaveData", "PalWorldBaseInfoSaveData", lstParts)]
    )
    SaveFile(bytData, "none").write(pthWorld / META)


def world_name(pthWorld: Path) -> str:
    """The name in the game's menu, without opening the big file."""
    try:
        bytData = open_file(pthWorld / META).bytData
        _strClass, intAt = read_header(bytData)
        dicSelf = inside(bytData, tag_map(bytData, intAt, len(bytData))["SaveData"])
        return str(value(bytData, dicSelf["WorldName"]))
    except (SaveError, TagError, KeyError):
        return ""


def to_server(pthWorld: Path, strHostId: str, fncShow: Show = _silent) -> Report:
    """Makes a copied co-op world ready for a server. The host gets the ID they will have there.

    Without an ID the host stays as they are, which is right for a world that was never co-op.
    """
    objReport = change_people(pthWorld, {HOST_ID: strHostId}, fncShow) if strHostId else Report()
    # The map the host uncovered lives on the host's own computer, and the settings live in the server's file.
    for strFile in (LOCAL, OPTIONS):
        if (pthWorld / strFile).is_file():
            replace_with_retry(pthWorld / strFile, pthWorld / f"{strFile}.aside")
    if not look(pthWorld).lstPeople:
        objReport.lstNotes.append("Nobody has played in this world yet.")
    return objReport


def to_coop(pthWorld: Path, strHostId: str, strName: str = "", fncShow: Show = _silent) -> Report:
    """Makes a copied server world ready for co-op. The chosen player becomes the host."""
    objReport = change_people(pthWorld, {strHostId: HOST_ID}, fncShow) if strHostId != HOST_ID else Report()
    label_world(pthWorld, strName)
    intPeople = len(look(pthWorld).lstPeople)
    if intPeople > 4:
        objReport.lstNotes.append(
            f"Four people can play at once in a co-op world. All {intPeople} characters are kept, "
            "so everybody still finds their own when they join."
        )
    return objReport
