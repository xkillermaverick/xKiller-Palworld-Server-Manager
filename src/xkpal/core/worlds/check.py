"""Checks a world file by file, and repairs what can be repaired.

What does not belong in a save is cut away. What cannot be repaired is brought back from the newest good copy: the game
keeps its own beside the world, and this app has its backups. Somebody can also choose a copy and go back to it whole.
Like every job here, a repair works on a copy.
"""

from __future__ import annotations

import contextlib
import re
import shutil
import zipfile
import zlib
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path

from xkpal.core.files import replace_with_retry
from xkpal.core.text import when
from xkpal.core.worlds import clean
from xkpal.core.worlds.build import text as write_text
from xkpal.core.worlds.ids import find_places
from xkpal.core.worlds.moves import label_world
from xkpal.core.worlds.people import (
    LEVEL,
    LOCAL,
    META,
    OPTIONS,
    PLAYERS,
    WorldInfo,
    player_files,
    read_people,
)
from xkpal.core.worlds.savefile import HEADER, LARGEST, START, SaveError, SaveFile, open_bytes, open_file
from xkpal.core.worlds.tags import HOST, TagError, id_at, id_bytes, id_text, inside, read_header, tag_map

type Show = Callable[[str, float], None]

_PLAYER_CLASS = "PalWorldPlayerSaveGame"
_SCRIPT = "/Script/Pal."
# What stands eight bytes after the start of a save.
_MARKS = re.compile(rb"PlZ[12]|PlM1")
_AGAIN = "The world was only half repaired, so nothing was changed. "


class Health(StrEnum):
    """How a part of a world is."""

    GOOD = "good"
    NOTE = "note"
    BAD = "bad"


class Fix(StrEnum):
    """What helps."""

    NONE = ""
    # The file's beginning is wrong, but the rest is whole.
    BEGINNING = "beginning"
    # A game update once wrote the wrong kind into players' files, and those players had to start over.
    KIND = "kind"
    OWN_ID = "own_id"
    LABEL = "label"
    ASIDE = "aside"
    # Something was added after the end of a save, and can be cut away.
    CUT = "cut"
    # A program beside the saves, which goes into the closed folder.
    HOLD = "hold"
    COPY = "copy"


@dataclass(slots=True)
class Finding:
    """What a check says about one file."""

    strFile: str
    enmHealth: Health
    strText: str
    enmFix: Fix = Fix.NONE


@dataclass(slots=True)
class Result:
    """What a check found."""

    lstFindings: list[Finding] = field(default_factory=list)
    # Who is in the world, when it opens.
    objWorld: WorldInfo | None = None

    @property
    def blnGood(self) -> bool:
        """Nothing has to be done."""
        return all(objOne.enmHealth is not Health.BAD for objOne in self.lstFindings)

    @property
    def blnFixable(self) -> bool:
        """There is something this app can do."""
        return any(objOne.enmFix is not Fix.NONE for objOne in self.lstFindings)


def rescue(bytFile: bytes) -> SaveFile | None:
    """Opens a save whose first bytes are damaged, or with something in front of it, by looking for the save itself."""
    objSave = _without_beginning(bytFile) or _behind_something(bytFile)
    if objSave is None or clean.inside(objSave):
        return None
    clean.cut(objSave)
    return objSave


def _without_beginning(bytFile: bytes) -> SaveFile | None:
    """Unpacks what comes after a damaged header."""
    for intFrom in (HEADER, 2 * HEADER, 0):
        bytData = bytFile[intFrom:]
        for _ in range(2):
            try:
                objZip = zlib.decompressobj()
                bytData = objZip.decompress(bytData, LARGEST)
            except zlib.error:
                break
            if not objZip.eof:
                break
            if bytData[:4] == START:
                return SaveFile(bytearray(bytData), "PlZ1")
    return None


def _behind_something(bytFile: bytes) -> SaveFile | None:
    """Looks for a whole save further back in the file. Some viruses put themselves in front of what they find."""
    for mchMark, _ in zip(_MARKS.finditer(bytFile), range(9), strict=False):
        with contextlib.suppress(SaveError):
            return open_bytes(bytFile[max(mchMark.start() - 8, 0) :])
    return None


def _open(pthFile: Path, strFile: str, lstFindings: list[Finding]) -> SaveFile | None:
    """Opens one file, and notes when it does not work or holds something that does not belong there."""
    try:
        objSave = open_file(pthFile)
    except SaveError as excWhy:
        blnRescue = False
        with contextlib.suppress(OSError):
            blnRescue = rescue(pthFile.read_bytes()) is not None
        strWhat = clean.is_program(pthFile)
        strWhy = f"This is {strWhat}, not a save." if strWhat else str(excWhy)
        strMore = " The rest of it is whole." if blnRescue else ""
        lstFindings.append(Finding(strFile, Health.BAD, strWhy + strMore, Fix.BEGINNING if blnRescue else Fix.COPY))
        return None
    if strWhy := clean.inside(objSave):
        lstFindings.append(Finding(strFile, Health.BAD, strWhy, Fix.COPY))
    elif strWhy := clean.behind_end(objSave):
        lstFindings.append(Finding(strFile, Health.BAD, strWhy, Fix.CUT))
    return objSave


def check_beside(pthWorld: Path) -> list[Finding]:
    """Looks for programs in a world's own folder, with the game's old copies. Those are not part of the world."""
    return [Finding(strFile, Health.BAD, strWhy, Fix.HOLD) for strFile, strWhy in clean.strangers(pthWorld)]


def _check_player(objSave: SaveFile, strId: str) -> Finding | None:
    """Looks into a player's own file."""
    strFile = f"{PLAYERS}/{strId}.sav"
    try:
        strClass, intAt = read_header(objSave.bytData)
        dicSelf = inside(objSave.bytData, tag_map(objSave.bytData, intAt, len(objSave.bytData))["SaveData"])
        strInside = id_text(id_at(objSave.bytData, dicSelf["PlayerUId"].intAt))
    except (TagError, KeyError) as excWhy:
        return Finding(strFile, Health.BAD, f"The file opens, but its contents are damaged. {excWhy}", Fix.COPY)
    if strClass != _SCRIPT + _PLAYER_CLASS:
        if strClass.endswith(_PLAYER_CLASS):
            return Finding(strFile, Health.BAD, "The game would not recognize this player and ask for a new one.", Fix.KIND)
        return Finding(strFile, Health.BAD, "This is not a player's file.", Fix.COPY)
    if strInside != strId:
        return Finding(strFile, Health.BAD, f"The file belongs to another ID, {strInside[:8]}.", Fix.OWN_ID)
    return None


def _check_people(pthWorld: Path, objWorld: WorldInfo, lstFindings: list[Finding]) -> None:
    """Compares the players in the world with their files."""
    dicFiles = player_files(pthWorld)
    for objOne in objWorld.lstPeople:
        if objOne.strId not in dicFiles:
            strText = (
                f"The file of {objOne.strShown} (level {objOne.intLevel}) is missing. They would start as a new player."
            )
            lstFindings.append(Finding(f"{PLAYERS}/{objOne.strId}.sav", Health.BAD, strText, Fix.COPY))
    setThere = {objOne.strId for objOne in objWorld.lstPeople}
    for strId in dicFiles.keys() - setThere:
        strText = "This player is not in the world itself. That is normal for someone who left before making a character."
        lstFindings.append(Finding(f"{PLAYERS}/{strId}.sav", Health.NOTE, strText))
    lstFindings.extend(
        Finding(LEVEL, Health.NOTE, f"The guild {objGroup.strName!r} has a leader who is not in it.")
        for objGroup in objWorld.lstGuilds
        if objGroup.bytLeader and objGroup.bytLeader not in {objMember.bytId for objMember in objGroup.lstMembers}
    )


def check_world(pthWorld: Path, *, blnServer: bool = False, fncShow: Show = lambda _strWhat, _dblDone: None) -> Result:
    """Opens every file of a world and says how it is. Changes nothing."""
    objResult = Result()
    lstFindings = objResult.lstFindings
    fncShow("Opening the world", 0.0)
    if not (pthWorld / LEVEL).is_file():
        lstFindings.append(Finding(LEVEL, Health.BAD, "The world itself is missing.", Fix.COPY))
    elif objSave := _open(pthWorld / LEVEL, LEVEL, lstFindings):
        try:
            objResult.objWorld = read_people(pthWorld, objSave)
            # Looking for the host's ID leads through nearly everything, so this also finds damage deep inside.
            fncShow("Looking through the world", 0.3)
            find_places(objSave.bytData, {HOST}, objResult.objWorld.setBodies)
        except (SaveError, TagError, KeyError) as excWhy:
            lstFindings.append(Finding(LEVEL, Health.BAD, f"The world opens, but a part is damaged. {excWhy}", Fix.COPY))
    dicFiles = player_files(pthWorld)
    for intDone, (strId, pthFile) in enumerate(dicFiles.items()):
        fncShow("Checking the players", 0.5 + 0.4 * intDone / len(dicFiles))
        if (objSave := _open(pthFile, f"{PLAYERS}/{strId}.sav", lstFindings)) and (objBad := _check_player(objSave, strId)):
            lstFindings.append(objBad)
    for pthFile in sorted((pthWorld / PLAYERS).glob("*_dps.sav")):
        _open(pthFile, f"{PLAYERS}/{pthFile.name}", lstFindings)
    if objResult.objWorld:
        _check_people(pthWorld, objResult.objWorld, lstFindings)
    _check_small(pthWorld, blnServer, lstFindings)
    fncShow("Checked", 1.0)
    return objResult


def _check_small(pthWorld: Path, blnServer: bool, lstFindings: list[Finding]) -> None:
    """The label, the settings and the host's map."""
    lstLabel: list[Finding] = []
    if not (pthWorld / META).is_file() or not _open(pthWorld / META, META, lstLabel) or lstLabel:
        lstFindings.append(
            Finding(META, Health.BAD, "The world's label for the game's menu is missing or damaged.", Fix.LABEL)
        )
    if (pthWorld / OPTIONS).is_file() and _open(pthWorld / OPTIONS, OPTIONS, lstFindings) and blnServer:
        strText = "This world has settings of its own from co-op. They win over everything under World settings."
        lstFindings.append(Finding(OPTIONS, Health.BAD, strText, Fix.ASIDE))
    if (pthWorld / LOCAL).is_file():
        _open(pthWorld / LOCAL, LOCAL, lstFindings)


# Copies to go back to


@dataclass(frozen=True, slots=True)
class Copy:
    """An older copy of a world."""

    pthFrom: Path
    dblMadeAt: float
    strWhat: str

    def take(self, strFile: str, pthTarget: Path) -> bool:
        """Copies one file out. Says False when it is not in there."""
        try:
            pthTarget.parent.mkdir(parents=True, exist_ok=True)
            if self.pthFrom.is_dir():
                shutil.copyfile(self.pthFrom / strFile, pthTarget)
            else:
                with (
                    zipfile.ZipFile(self.pthFrom) as filArchive,
                    filArchive.open(f"world/{strFile}") as filFrom,
                    pthTarget.open("wb") as filTo,
                ):
                    shutil.copyfileobj(filFrom, filTo, 1 << 20)
        except (OSError, KeyError, zipfile.BadZipFile):
            pthTarget.unlink(missing_ok=True)
            return False
        return True

    def players(self) -> list[str]:
        """The players' files in this copy."""
        if self.pthFrom.is_dir():
            return [f"{PLAYERS}/{pthFile.name}" for pthFile in sorted((self.pthFrom / PLAYERS).glob("*.sav"))]
        with zipfile.ZipFile(self.pthFrom) as filArchive:
            strFront = f"world/{PLAYERS}/"
            return [
                strName.removeprefix("world/")
                for strName in filArchive.namelist()
                if strName.startswith(strFront) and strName.endswith(".sav") and strName.count("/") == 2
            ]


def copies(pthWorld: Path, itrBackups: Iterable[tuple[Path, float]] = ()) -> list[Copy]:
    """Every older copy of a world, the newest first: the game's own beside it, and this app's backups."""
    lstFound = []
    for pthLevel in (pthWorld / "backup").glob(f"*/*/{LEVEL}"):
        with contextlib.suppress(OSError):
            lstFound.append(Copy(pthLevel.parent, pthLevel.stat().st_mtime, "the game's own copy"))
    lstFound += [Copy(pthZip, dblMadeAt, "a backup of this app") for pthZip, dblMadeAt in itrBackups]
    return sorted(lstFound, key=lambda objCopy: -objCopy.dblMadeAt)


# Repair


def _fix_kind(pthFile: Path) -> None:
    """Writes the right kind into a player's file."""
    objSave = open_file(pthFile)
    strClass, intEnd = read_header(objSave.bytData)
    intFrom = intEnd - len(write_text(strClass))
    objSave.bytData[intFrom:intEnd] = write_text(_SCRIPT + _PLAYER_CLASS)
    objSave.write(pthFile)


def _fix_own_id(pthFile: Path) -> None:
    """Writes the ID from the file's name into the file."""
    objSave = open_file(pthFile)
    _strClass, intAt = read_header(objSave.bytData)
    dicSelf = inside(objSave.bytData, tag_map(objSave.bytData, intAt, len(objSave.bytData))["SaveData"])
    lstPlaces = [dicSelf["PlayerUId"].intAt]
    if "IndividualId" in dicSelf:
        lstPlaces.append(inside(objSave.bytData, dicSelf["IndividualId"])["PlayerUId"].intAt)
    for intPlace in lstPlaces:
        objSave.bytData[intPlace : intPlace + 16] = id_bytes(pthFile.stem)
    objSave.write(pthFile)


def _bring_back(pthWorld: Path, strFile: str, lstCopies: list[Copy]) -> str:
    """Puts the newest good copy of one file back. Says which one it was, or nothing when there is none."""
    pthTrial = pthWorld / f"{Path(strFile).name}.trial"
    for objCopy in lstCopies:
        if not objCopy.take(strFile, pthTrial):
            continue
        try:
            objSave = open_file(pthTrial)
            if clean.inside(objSave):
                raise SaveError("This copy is damaged too.")
            if clean.behind_end(objSave):
                clean.cut(objSave)
                objSave.write(pthTrial)
            if strFile == LEVEL:
                read_people(pthWorld, objSave)
            elif (
                strFile.startswith(PLAYERS) and "_dps" not in strFile and _check_player(objSave, Path(strFile).stem.upper())
            ):
                raise SaveError("This copy is damaged too.")
        except (SaveError, TagError):
            pthTrial.unlink(missing_ok=True)
            continue
        (pthWorld / strFile).parent.mkdir(exist_ok=True)
        replace_with_retry(pthTrial, pthWorld / strFile)
        return _from(objCopy)
    return ""


def _from(objCopy: Copy) -> str:
    """Where a copy came from, in words."""
    return f"{objCopy.strWhat} ({when(objCopy.dblMadeAt)})"


def _bring_world_back(pthWorld: Path, lstCopies: list[Copy]) -> str:
    """Puts a whole older world back. The players' files go with it, because the two have to fit together."""
    for objCopy in lstCopies:
        strFrom = _bring_back(pthWorld, LEVEL, [objCopy])
        if strFrom:
            for strFile in objCopy.players():
                _bring_back(pthWorld, strFile, [objCopy])
            return strFrom
    return ""


def replace_world(pthWorld: Path, objCopy: Copy) -> list[str]:
    """Puts one older copy in place of a copied world, with everybody's files. The host's map and the rules stay."""
    shutil.rmtree(pthWorld / PLAYERS, ignore_errors=True)
    strFrom = _bring_world_back(pthWorld, [objCopy])
    if not strFrom:
        raise SaveError("This copy is damaged too, so nothing was changed. Choose another one.")
    if not _bring_back(pthWorld, META, [objCopy]):
        (pthWorld / META).unlink(missing_ok=True)
    return [f"The world was replaced with {strFrom}. What happened after that is lost."]


def file_name(strFile: str, objWorld: WorldInfo | None) -> str:
    """What to call a file: the player's name for a player's file, and what it is for the others."""
    if not strFile.startswith(PLAYERS):
        return {LEVEL: "The world", META: "The label", OPTIONS: "The co-op settings", LOCAL: "The host's map"}.get(
            strFile, strFile
        )
    strId = Path(strFile).stem.upper().removesuffix("_DPS")
    objOne = objWorld.find(strId) if objWorld else None
    strName = objOne.strShown if objOne else f"player {strId[:8]}"
    return f"The Pal storage of {strName}" if "_dps" in strFile else f"The file of {strName}"


def repair_world(pthWorld: Path, objResult: Result, lstCopies: list[Copy]) -> list[str]:
    """Repairs a copied world and says what was done. What is not possible is said too, and the rest goes on."""
    lstDone: list[str] = []
    objLevel = next(
        (objOne for objOne in objResult.lstFindings if objOne.strFile == LEVEL and objOne.enmFix is Fix.COPY), None
    )
    if objLevel:
        strFrom = _bring_world_back(pthWorld, lstCopies)
        if not strFrom:
            raise SaveError(
                "The world itself is damaged, and there is no good copy of it. "
                "If you have one elsewhere, bring it in with World tools."
            )
        lstDone.append(f"The world was brought back from {strFrom}. What happened after that is lost.")
        objResult = check_world(pthWorld)
    for objOne in objResult.lstFindings:
        pthFile = pthWorld / objOne.strFile
        strName = file_name(objOne.strFile, objResult.objWorld)
        if objOne.enmFix is Fix.BEGINNING:
            objSave = rescue(pthFile.read_bytes())
            if objSave is None:
                raise SaveError(f"{_AGAIN}{strName} could not be opened.")
            objSave.write(pthFile)
            lstDone.append(f"{strName} opens again. Its beginning was damaged, and nothing was lost.")
        elif objOne.enmFix is Fix.CUT:
            objSave = open_file(pthFile)
            clean.cut(objSave)
            objSave.write(pthFile)
            lstDone.append(f"{strName} is clean again. What was after its end is gone, and nothing was lost.")
        elif objOne.enmFix is Fix.KIND:
            _fix_kind(pthFile)
            lstDone.append(f"{strName} is recognized by the game again.")
        elif objOne.enmFix is Fix.OWN_ID:
            _fix_own_id(pthFile)
            lstDone.append(f"{strName} has the right ID in it again.")
        elif objOne.enmFix is Fix.ASIDE:
            replace_with_retry(pthFile, pthFile.with_name(f"{OPTIONS}.aside"))
            lstDone.append("The settings from co-op were set aside, so World settings count again.")
        elif objOne.enmFix is Fix.COPY:
            strFrom = _bring_back(pthWorld, objOne.strFile, lstCopies)
            strGone = f"{strName} could not be repaired, because there is no good copy of it."
            lstDone.append(f"{strName} was brought back from {strFrom}." if strFrom else strGone)
    if any(objOne.enmFix is Fix.LABEL for objOne in objResult.lstFindings):
        label_world(pthWorld)
        lstDone.append("The world's label for the game's menu was made again.")
    return lstDone
