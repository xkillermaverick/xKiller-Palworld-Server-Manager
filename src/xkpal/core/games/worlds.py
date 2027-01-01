"""The worlds of a game: where they are, when a backup of them is whole, and if a crash hurt them.

For many games the list says where the worlds are, and every game made with the Unreal Engine has the same place for
them. For the others the folder is found by looking at what the server writes, and somebody can choose it.

Many games begin a new world when they cannot read the old one. So before a start after a crash the files written last
are looked at: empty, full of nothing but zeros, or cut off. That is what a power cut in the middle of saving leaves.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import re
import sqlite3
import time
import zipfile
import zlib
from collections.abc import Callable
from pathlib import Path

from ..layout import WINDOWS
from ..tasks import Task
from .catalog import Game
from .fetch import NOTES

logApp = logging.getLogger(__name__)

# What is not worth a backup, or can be fetched again.
_FILES = re.compile(r".*\.(log|dmp|mdmp|tmp|temp|pid|lock|lck)", re.IGNORECASE)
_FOLDERS = re.compile(
    r"logs?|crash(es|dumps|reports?|reportclient)?|(web|shader)?cache|temp|tmp|steamapps|\.steam|monobleedingedge|binaries"
    r"|java|dotnet|libraries|versions|screenshots|\.outpost-.*",
    re.IGNORECASE,
)
# Programs and what they load. A game that writes these is no world.
_NO_WORLD = re.compile(r".*\.(exe|dll|so|pak|ucas|utoc|jar|pdb|sig)|(output_)?logs?\b.*", re.IGNORECASE)
_LIKE = re.compile(r"save|world|universe|galax|storage|profile|persist|userdata|island|shard|cluster", re.IGNORECASE)
_DEEP, _MOST_LOOKED = 7, 200_000
# Seconds without a write until a backup begins, and how long that is waited for.
_QUIET, _PATIENCE = 3, 60
_RECENT = 24 * 3600
_MUCH = 2 * 1024**3
_PAGE = 65536

# How Minecraft is asked to write nothing for a moment: the words, what asks again, what it says, and how it goes on.
_JAVA = (("save-off", "save-all flush"), "", r"Saved the (game|world)", "save-on")
_BEDROCK = (("save hold",), "save query", r"ready to be copied", "save resume")
_HOLD: dict[str, tuple[tuple[str, ...], str, str, str]] = {
    **dict.fromkeys(("minecraft-java", "mohist", "ketting"), _JAVA),
    **dict.fromkeys(("minecraft-bedrock", "endstone", "levilamina"), _BEDROCK),
}


def skip(strName: str) -> bool:
    """Says if a file or a folder, which ends with a stroke, stays out of a backup."""
    if strName.endswith("/"):
        return _FOLDERS.fullmatch(strName[:-1]) is not None
    return strName == NOTES or _FILES.fullmatch(strName) is not None


def _outside(objGame: Game) -> Path | None:
    """Worlds that lie with the person and not with the game."""
    if objGame.strId != "satisfactory":
        return None
    pthHome = Path(os.environ.get("LOCALAPPDATA", "")) if WINDOWS else Path.home() / ".config" / "Epic"
    return pthHome / "FactoryGame" / "Saved" / "SaveGames"


def folder(objGame: Game, pthRoot: Path, strChosen: str = "") -> Path | None:
    """The folder with the worlds, or nothing while nobody knows it."""
    if strWorld := strChosen or objGame.text("world"):
        return pthRoot if strWorld == "." else pthRoot / strWorld
    if (pthOut := _outside(objGame)) is not None:
        return pthOut
    with contextlib.suppress(OSError):
        # The Unreal Engine: a folder with the name of the project, and "Saved" in it.
        lstSaved = [
            pthSaved for pthSaved in pthRoot.glob("*/Saved") if pthSaved.is_dir() and pthSaved.parent.name != "Engine"
        ]
        if len(lstSaved) == 1:
            return lstSaved[0]
        return next((pthSaved for pthSaved in lstSaved if (pthSaved / "SaveGames").is_dir()), None)
    return None


def learn(pthRoot: Path, dblSince: float) -> str:
    """Which folder a server wrote its world to, when only one looks like it. From the folder of the game."""
    setFound, intLooked = set[str](), 0
    for strFolder, lstNames, lstFiles in os.walk(pthRoot):
        pthFolder = Path(strFolder)
        tupParts = pthFolder.relative_to(pthRoot).parts
        lstNames[:] = [strName for strName in lstNames if len(tupParts) < _DEEP and not skip(f"{strName}/")]
        intLooked += len(lstFiles)
        if intLooked > _MOST_LOOKED:
            break
        intNamed = next((intAt for intAt, strPart in enumerate(tupParts) if _LIKE.search(strPart)), -1)
        if intNamed < 0:
            continue
        for strFile in lstFiles:
            if skip(strFile) or _NO_WORLD.fullmatch(strFile):
                continue
            with contextlib.suppress(OSError):
                if (pthFolder / strFile).stat().st_mtime >= dblSince:
                    setFound.add("/".join(tupParts[: intNamed + 1]))
                    break
    return setFound.pop() if len(setFound) == 1 else ""


def _all(pthWorld: Path) -> list[tuple[Path, os.stat_result]]:
    """The files of the worlds, the newest first."""
    lstAll = []
    for strFolder, lstNames, lstFiles in os.walk(pthWorld):
        lstNames[:] = [strName for strName in lstNames if not skip(f"{strName}/")]
        for strFile in lstFiles:
            if not skip(strFile):
                with contextlib.suppress(OSError):
                    lstAll.append((Path(strFolder) / strFile, (Path(strFolder) / strFile).stat()))
    return sorted(lstAll, key=lambda tupOne: tupOne[1].st_mtime, reverse=True)


# A quiet moment


def holds(objGame: Game) -> bool:
    """Says if the game can be asked to write nothing."""
    return objGame.strId in _HOLD


def hold(objGame: Game, fncTell: Callable[[str], object], fncHeard: Callable[[], list[str]], objTask: Task) -> None:
    """Asks the game to write everything down and then nothing more, and waits until it says so."""
    tupHow, strAsk, strHeld, _strGo = _HOLD[objGame.strId]
    fncHeard()
    for strOne in tupHow:
        fncTell(strOne)
    for _intSecond in range(_PATIENCE):
        objTask.sleep(1)
        if any(re.search(strHeld, strLine) for strLine in fncHeard()):
            return
        if strAsk:
            fncTell(strAsk)


def let_go(objGame: Game, fncTell: Callable[[str], object]) -> None:
    """Lets it write again."""
    fncTell(_HOLD[objGame.strId][3])


def settle(pthWorld: Path, objTask: Task) -> None:
    """Waits until nothing was written for some seconds. A game that never rests is copied all the same."""
    for _intSecond in range(_PATIENCE):
        if not (lstAll := _all(pthWorld)) or time.time() - lstAll[0][1].st_mtime > _QUIET:
            return
        objTask.sleep(1)


# Is it whole?


def hurt(pthWorld: Path) -> list[str]:
    """The files that were written last and are broken now."""
    lstBad: list[str] = []
    lstAll = _all(pthWorld) if pthWorld.is_dir() else []
    if not lstAll:
        return []
    dblFrom, intRead = lstAll[0][1].st_mtime - _RECENT, 0
    for pthFile, objFacts in lstAll:
        if objFacts.st_mtime < dblFrom or intRead > _MUCH or len(lstBad) >= 20:
            break
        intRead += objFacts.st_size
        with contextlib.suppress(OSError):
            if strBad := broken(pthFile):
                strName = pthFile.relative_to(pthWorld).as_posix()
                logApp.warning("%s %s", strName, strBad)
                lstBad.append(strName)
    return lstBad


def broken(pthFile: Path) -> str:
    """What is wrong inside of one file, or nothing. An empty one says nothing: many games keep some."""
    intSize = pthFile.stat().st_size
    if not intSize:
        return ""
    with pthFile.open("rb") as filOne:
        bytHead = filOne.read(_PAGE)
        if not bytHead.strip(b"\0"):
            # Some begin with nothing on purpose.
            while bytPart := filOne.read(1024 * 1024):
                if bytPart.strip(b"\0"):
                    return ""
            return "holds nothing but zeros"
        if intSize >= _PAGE and pthFile.suffix.casefold() not in (".mca", ".mcr", ".ldb"):
            # The drive had given it its room when the power went, but nothing was in it yet.
            filOne.seek(intSize - _PAGE // 2)
            if not filOne.read().strip(b"\0"):
                return "ends in nothing but zeros"
    if bytHead.startswith(b"SQLite format 3\0"):
        return _database(pthFile)
    if bytHead.startswith(b"PK\x03\x04"):
        return "" if zipfile.is_zipfile(pthFile) else "is cut off"
    if bytHead.startswith(b"\x1f\x8b\x08") and intSize < 64 * 1024**2:
        objOpen = zlib.decompressobj(31)
        try:
            objOpen.decompress(pthFile.read_bytes())
        except zlib.error:
            return "is damaged"
        return "" if objOpen.eof else "is cut off"
    if pthFile.suffix.casefold() == ".json" and intSize < 32 * 1024**2 and bytHead.lstrip()[:1] in (b"{", b"["):
        try:
            json.loads(pthFile.read_bytes())
        except ValueError:
            # Settings with remarks in them cannot be read either. Only one without its end was cut off.
            return "" if pthFile.read_bytes().rstrip()[-1:] in (b"}", b"]") else "is cut off"
    return ""


def _database(pthFile: Path) -> str:
    """Says if a database is as long as it says itself. One that was in the middle of a change heals itself."""
    if any(Path(f"{pthFile}{strEnd}").exists() for strEnd in ("-wal", "-journal")):
        return ""
    try:
        with contextlib.closing(sqlite3.connect(f"{pthFile.as_uri()}?mode=ro", uri=True, timeout=2)) as objData:
            objData.execute("SELECT count(*) FROM sqlite_master").fetchone()
    except sqlite3.DatabaseError as excError:
        return "is damaged" if "malformed" in str(excError) or "not a database" in str(excError) else ""
    with pthFile.open("rb") as filOne:
        bytHead = filOne.read(100)
    intPage = int.from_bytes(bytHead[16:18]) or 1
    intPage = 65536 if intPage == 1 else intPage
    blnSure = bytHead[24:28] == bytHead[92:96]
    return "is cut off" if blnSure and pthFile.stat().st_size < int.from_bytes(bytHead[28:32]) * intPage else ""
