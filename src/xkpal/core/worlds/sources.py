"""Finds Palworld worlds on this computer: from Steam, from the Xbox app, on the server, in a folder or in a zip."""

from __future__ import annotations

import contextlib
import os
import shutil
import tempfile
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path, PurePosixPath

from xkpal.core.files import folder_size, open_zip
from xkpal.core.layout import MAC, WINDOWS, steam_libraries
from xkpal.core.worlds import xbox
from xkpal.core.worlds.moves import copy_world, world_name
from xkpal.core.worlds.people import LEVEL, LOCAL, META, OPTIONS, PLAYERS
from xkpal.core.worlds.savefile import LARGEST, SaveError

_GAME = "1623730"
_SAVES = Path("Pal") / "Saved" / "SaveGames"
# Everything in a world together. More than this is not a world.
_LARGEST_ZIP = 4 * LARGEST
_WANTED = {LEVEL.lower(): LEVEL, META.lower(): META, LOCAL.lower(): LOCAL, OPTIONS.lower(): OPTIONS}


class DamagedZip(SaveError):
    """A zip that cannot be read from end to end. ``mending.rescue`` may still find something in it."""


class Place(StrEnum):
    """Where a world is."""

    SERVER = "server"
    STEAM = "steam"
    XBOX = "xbox"
    FOLDER = "folder"
    ZIP = "zip"


@dataclass(frozen=True, slots=True)
class Found:
    """One world that was found."""

    enmPlace: Place
    # The world folder, the zip, or the folder of an Xbox account.
    pthFrom: Path
    strWorldId: str = ""
    strName: str = ""
    # The Steam ID or the Xbox account the world belongs to.
    strAccount: str = ""
    dblSavedAt: float = 0.0
    intSize: int = 0
    # The server loads this one.
    blnActive: bool = False

    @property
    def strShown(self) -> str:
        """What to call the world."""
        return self.strName or (f"World {self.strWorldId[:8]}" if self.strWorldId else self.pthFrom.stem)


def steam_saves() -> list[Path]:
    """The folders where the game from Steam keeps its worlds. Each account has a folder in there."""
    lstRoots: list[Path] = []
    if WINDOWS:
        if strLocal := os.environ.get("LOCALAPPDATA"):
            lstRoots.append(Path(strLocal) / _SAVES)
    elif MAC:
        # The game is in a closed space of its own there.
        for pthOne in (Path.home() / "Library" / "Containers").glob("*alworld*"):
            lstRoots += [
                pthOne / "Data" / "Library" / "Application Support" / "Epic" / _SAVES,
                pthOne / "Data" / "Library" / "Application Support" / _SAVES,
            ]
    else:
        pthInside = Path("pfx/drive_c/users/steamuser/AppData/Local") / _SAVES
        lstRoots += [pthOne / "steamapps" / "compatdata" / _GAME / pthInside for pthOne in steam_libraries()]
    dicSeen = {pthRoot.resolve(): pthRoot for pthRoot in lstRoots if pthRoot.is_dir()}
    return list(dicSeen.values())


def steam_accounts() -> list[Path]:
    """The folder of every Steam account that played on this computer."""
    lstFound = []
    for pthRoot in steam_saves():
        with contextlib.suppress(OSError):
            lstFound += [pthOne for pthOne in sorted(pthRoot.iterdir()) if pthOne.is_dir() and pthOne.name.isdecimal()]
    return lstFound


def describe(pthWorld: Path, enmPlace: Place, strAccount: str = "", blnActive: bool = False) -> Found:
    """What is known about a world folder without opening its big file."""
    try:
        dblSavedAt = (pthWorld / LEVEL).stat().st_mtime
    except OSError as excWhy:
        raise SaveError("There is no world in this folder.") from excWhy
    return Found(
        enmPlace,
        pthWorld,
        pthWorld.name if len(pthWorld.name) == 32 else "",
        world_name(pthWorld),
        strAccount,
        dblSavedAt,
        folder_size(pthWorld),
        blnActive,
    )


def _folders(pthRoot: Path) -> Iterator[Path]:
    """The worlds in a folder."""
    with contextlib.suppress(OSError):
        yield from (pthOne for pthOne in sorted(pthRoot.iterdir()) if (pthOne / LEVEL).is_file())


def _xbox_worlds() -> Iterator[Found]:
    """The worlds of the Xbox app."""
    for pthAccount in xbox.accounts():
        with contextlib.suppress(SaveError):
            objIndex = xbox.read_index(pthAccount)
            for strWorld, lstParts in xbox.worlds(objIndex).items():
                intSize = sum(objPart.intSize for _strFile, objPart in lstParts)
                with tempfile.TemporaryDirectory(prefix="xkpal-") as strFolder:
                    for strFile, objPart in lstParts:
                        if strFile == META:
                            with contextlib.suppress(SaveError, OSError):
                                shutil.copyfile(objIndex.data(objPart), Path(strFolder) / META)
                    strName = world_name(Path(strFolder))
                dblAt = max(xbox.when(objPart.intTime) for _strFile, objPart in lstParts)
                yield Found(Place.XBOX, pthAccount, strWorld, strName, pthAccount.name[:16], dblAt, intSize)


def find(pthServerWorlds: Path | None = None, strActive: str = "") -> list[Found]:
    """Every world on this computer, the newest first."""
    lstFound: list[Found] = []
    if pthServerWorlds:
        lstFound += [
            describe(pthWorld, Place.SERVER, blnActive=pthWorld.name.lower() == strActive.lower())
            for pthWorld in _folders(pthServerWorlds)
        ]
    for pthAccount in steam_accounts():
        lstFound += [describe(pthWorld, Place.STEAM, pthAccount.name) for pthWorld in _folders(pthAccount)]
    lstFound += _xbox_worlds()
    return sorted(lstFound, key=lambda objOne: (not objOne.blnActive, -objOne.dblSavedAt))


def from_path(pthPicked: Path) -> Found:
    """A world the user picked: its folder, a folder around it, one of its files, or a zip."""
    if pthPicked.is_file() and pthPicked.suffix.lower() == ".zip":
        pthRoot, dicFiles = _in_zip(pthPicked)
        strWorld = pthRoot.name
        _read_once(pthPicked, dicFiles.values())
        objDetails = pthPicked.stat()
        return Found(
            Place.ZIP,
            pthPicked,
            strWorld if len(strWorld) == 32 else "",
            dblSavedAt=objDetails.st_mtime,
            intSize=objDetails.st_size,
        )
    pthFolder = pthPicked if pthPicked.is_dir() else pthPicked.parent
    if (pthFolder / LEVEL).is_file():
        return describe(pthFolder, Place.FOLDER)
    if pthFolder.name == PLAYERS and (pthFolder.parent / LEVEL).is_file():
        return describe(pthFolder.parent, Place.FOLDER)
    lstInside = list(_folders(pthFolder))
    if len(lstInside) == 1:
        return describe(lstInside[0], Place.FOLDER)
    if lstInside:
        raise SaveError("There are several worlds in this folder. Choose one of them.")
    raise SaveError("There is no world in this folder. Choose the one that has Level.sav in it.")


def _in_zip(pthZip: Path) -> tuple[PurePosixPath, dict[str, zipfile.ZipInfo]]:
    """The world in a zip: its folder there, and its files by the name they get outside."""
    try:
        with open_zip(pthZip) as filArchive:
            lstEntries = filArchive.infolist()
    except (OSError, zipfile.BadZipFile) as excWhy:
        raise DamagedZip("This zip cannot be opened. It may not have finished downloading.") from excWhy
    lstLevels = [
        PurePosixPath(objEntry.filename.replace("\\", "/"))
        for objEntry in lstEntries
        if PurePosixPath(objEntry.filename.replace("\\", "/")).name.lower() == LEVEL.lower()
    ]
    # The game's own copies have a "Level.sav" too. They are always deeper than the world.
    lstLevels.sort(key=lambda pthOne: len(pthOne.parts))
    if not lstLevels:
        raise SaveError("There is no world in this zip.")
    if len(lstLevels) > 1 and len(lstLevels[0].parts) == len(lstLevels[1].parts):
        raise SaveError("There are several worlds in this zip. Unpack it and choose one of them.")
    pthRoot = lstLevels[0].parent
    dicFiles: dict[str, zipfile.ZipInfo] = {}
    for objEntry in lstEntries:
        pthEntry = PurePosixPath(objEntry.filename.replace("\\", "/"))
        if objEntry.is_dir() or not pthEntry.is_relative_to(pthRoot):
            continue
        # Only names that belong to a world are used, so nothing in a zip can land anywhere else.
        tupParts = pthEntry.relative_to(pthRoot).parts
        if len(tupParts) == 1 and (strFile := _WANTED.get(tupParts[0].lower())):
            dicFiles[strFile] = objEntry
        elif len(tupParts) == 2 and tupParts[0].lower() == PLAYERS.lower() and _player_name(tupParts[1]):
            dicFiles[f"{PLAYERS}/{tupParts[1]}"] = objEntry
    if sum(objEntry.file_size for objEntry in dicFiles.values()) > _LARGEST_ZIP:
        raise SaveError("This zip is larger than any world.")
    return pthRoot, dicFiles


def _read_once(pthZip: Path, lstEntries: Iterable[zipfile.ZipInfo]) -> None:
    """Reads the files of a world in a zip to their end, so that damage is found before anything is done with them."""
    try:
        with open_zip(pthZip) as filArchive:
            for objEntry in lstEntries:
                if objEntry.flag_bits & 1:
                    raise SaveError("This zip has a password. Unpack it and choose the folder.")
                with filArchive.open(objEntry) as filFrom:
                    while filFrom.read(1 << 20):
                        pass
    except (OSError, zipfile.BadZipFile) as excWhy:
        raise DamagedZip("This zip is damaged, so nothing was taken from it.") from excWhy


def part_of_world(strName: str) -> bool:
    """Says if this is a file of a world, by its name in a zip. The game's own older copies inside a world are none."""
    strName = "/" + strName.replace("\\", "/").lower()
    if "/backup/world/" in strName or "/backup/local/" in strName:
        return False
    strFolder, _, strFile = strName.rpartition("/")
    return strFile in _WANTED or (strFolder.endswith(f"/{PLAYERS.lower()}") and _player_name(strFile))


def _player_name(strName: str) -> bool:
    """Says if this is how the game names a player's file."""
    strId = strName.lower().removesuffix(".sav").removesuffix("_dps")
    return strName.lower().endswith(".sav") and len(strId) == 32 and all(strOne in "0123456789abcdef" for strOne in strId)


def fetch(objFound: Found, pthTarget: Path) -> None:
    """Copies a world into an empty folder, wherever it comes from. The original is only read."""
    try:
        if objFound.enmPlace is Place.XBOX:
            xbox.take_out(xbox.read_index(objFound.pthFrom), objFound.strWorldId, pthTarget)
        elif objFound.enmPlace is Place.ZIP:
            with open_zip(objFound.pthFrom) as filArchive:
                for strFile, objEntry in _in_zip(objFound.pthFrom)[1].items():
                    pthFile = pthTarget / strFile
                    pthFile.parent.mkdir(parents=True, exist_ok=True)
                    with filArchive.open(objEntry) as filFrom, pthFile.open("wb") as filTo:
                        shutil.copyfileobj(filFrom, filTo, 1 << 20)
        else:
            copy_world(objFound.pthFrom, pthTarget)
    except zipfile.BadZipFile as excWhy:
        raise SaveError("This zip is damaged or has a password, so nothing was taken from it.") from excWhy
    except OSError as excWhy:
        raise SaveError(f"The world could not be copied: {excWhy}") from excWhy


def game_open() -> bool:
    """Says if Palworld itself is running here. It writes its worlds again when it closes."""
    import psutil

    for prcOne in psutil.process_iter(["name"]):
        strName = str(prcOne.info["name"] or "").lower()
        if strName.startswith("palworld-win") or strName in {"palworld.exe", "palworld"}:
            return True
    return False
