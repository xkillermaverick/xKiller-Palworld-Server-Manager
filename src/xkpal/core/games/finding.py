"""Finds servers of other games that are on this computer already, so that nobody has to look for their folders.

A folder is known by the program in it and by the note that Steam leaves beside what it installed. Several games start
with the same program, such as those made with Valve's engine. For those only the note counts, or a file that only one of
them has. Nothing found is started.
"""

from __future__ import annotations

import contextlib
import os
import re
from collections import Counter
from collections.abc import Collection, Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from ..finder import folders
from ..layout import steam_libraries
from .catalog import Game, all_games

_NOTE = re.compile(r"appmanifest_(\d{1,10})\.acf")
_INSTALLED = re.compile(r'"installdir"\s+"([^"]+)"')
# Programs that say nothing about a game.
_COMMON = frozenset(("java", "dotnet", "node", "python", "python3", "sh", "bash"))


@dataclass(frozen=True, slots=True)
class Place:
    """A server that was found."""

    objGame: Game
    pthFolder: Path


@cache
def _shared() -> Counter[str]:
    """How many games start with the same program."""
    return Counter(objGame.program for objGame in all_games() if objGame.program)


def _numbers(pthFolder: Path) -> set[int]:
    """What Steam installed right into a folder. A whole library has notes too, but they are about other folders."""
    pthApps = pthFolder / "steamapps"
    if (pthApps / "common").is_dir():
        return set()
    with contextlib.suppress(OSError):
        return {int(mchNote[1]) for pthOne in pthApps.iterdir() if (mchNote := _NOTE.fullmatch(pthOne.name))}
    return set()


def game_in(pthFolder: Path, setNumbers: Collection[int] = ()) -> Game | None:
    """Which server is in a folder, when that is clear."""
    setNotes, lstClear, lstNoted = {*setNumbers, *_numbers(pthFolder)}, list[Game](), list[Game]()
    for objGame in all_games():
        strProgram = objGame.program
        if not strProgram or Path(strProgram).stem in _COMMON or not (pthFolder / strProgram).is_file():
            continue
        if setNotes & {objGame.number("steam"), objGame.number("steamLinux")} - {0}:
            lstNoted.append(objGame)
        elif _shared()[strProgram] == 1 or ((strBeside := objGame.text("beside")) and (pthFolder / strBeside).is_file()):
            lstClear.append(objGame)
    if len(lstNoted) == 1 or (not lstNoted and len(lstClear) == 1):
        return (lstNoted or lstClear)[0]
    return _minecraft(pthFolder) if not lstNoted and not lstClear else None


def _minecraft(pthFolder: Path) -> Game | None:
    """A server of Minecraft has no program of its own. Its settings and its .jar are what is known about it."""
    if not (pthFolder / "server.properties").is_file() or not (pthFolder / "server.jar").is_file():
        return None
    return next((objGame for objGame in all_games() if objGame.strId == "minecraft-java"), None)


def _from_steam() -> Iterator[tuple[Path, set[int]]]:
    """What is in the libraries of Steam, each with its number."""
    for pthLibrary in steam_libraries():
        pthApps = pthLibrary / "steamapps"
        with contextlib.suppress(OSError):
            for pthNote in pthApps.glob("appmanifest_*.acf"):
                mchNumber, mchFolder = (
                    _NOTE.fullmatch(pthNote.name),
                    _INSTALLED.search(pthNote.read_text("utf-8", "replace")),
                )
                if mchNumber and mchFolder:
                    yield pthApps / "common" / mchFolder[1], {int(mchNumber[1])}


def look(itrKnown: Collection[Path]) -> list[Place]:
    """Looks where servers usually are, which takes a few seconds. Those on the list already are left out."""
    setSeen, lstFound = {os.path.normcase(pthOne) for pthOne in itrKnown}, list[Place]()
    for pthFolder, setNumbers in (*_from_steam(), *((pthOne, set[int]()) for pthOne in folders.usual(blnAll=True))):
        strKey = os.path.normcase(pthFolder)
        if strKey in setSeen or any(Path(strKey).is_relative_to(strKnown) for strKnown in itrKnown):
            continue
        setSeen.add(strKey)
        with contextlib.suppress(OSError):
            if (objGame := game_in(pthFolder, setNumbers)) is not None:
                lstFound.append(Place(objGame, pthFolder))
    return sorted(lstFound, key=lambda objPlace: objPlace.objGame.strName.casefold())
