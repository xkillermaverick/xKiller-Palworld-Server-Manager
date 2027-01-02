"""The programs that let a server take mods at all: BepInEx from Thunderstore, Carbon and Oxide for Rust.

BepInEx and Carbon stand in the door: a library that the system loads before the game. On Windows that is a file beside
the program, on Linux it has to be named at the start, which ``surroundings`` does. Take the file away, and the server
runs as its maker made it. Oxide changes files of the game itself, so it has to come back after each update of the game.
"""

from __future__ import annotations

import os
import re
import shutil
from collections.abc import Mapping
from pathlib import Path

from ..download import DownloadError, download, fetch_json
from ..files import read_json, write_json
from ..layout import LINUX, WINDOWS
from ..tasks import Task
from .opening import unpack
from .stores import OFF, Mod
from .stores.thunder import PACKS, newest, opened

_NOTES = "loader.json"
_CARBON = "https://github.com/CarbonCommunity/Carbon/releases/download/production_build/"
_OXIDE = "https://github.com/OxideMod/Oxide.Rust/releases/download/"
_CHANGED = "RustDedicated_Data/Managed/Assembly-CSharp.dll"  # What Oxide puts itself into.
# On Linux: the library, and the program it starts.
_DOORS = (
    ("libdoorstop.so", "carbon/managed/Carbon.Preloader.dll"),
    ("doorstop_libs/libdoorstop_x64.so", "BepInEx/core/BepInEx.Preloader.dll"),
    ("libdoorstop.so", "BepInEx/core/BepInEx.Preloader.dll"),
)


def offered(strGame: str) -> tuple[str, ...]:
    """Which ones the app can get for this game, the better one first."""
    if strGame == "rust":
        return ("Carbon", "Oxide")
    # Of the others only the package for Valheim has the library for Linux.
    return ("BepInEx",) if strGame in PACKS and (WINDOWS or strGame == "valheim") else ()


def _door(pthRoot: Path) -> Path | None:
    """The library that lets the loader in, whether it is turned on or off."""
    tupAll = (("winhttp.dll", "BepInEx/core"), ("winhttp.dll", "carbon/managed")) if WINDOWS else _DOORS
    for strLibrary, strNeeds in tupAll:
        for strEnd in ("", OFF):
            pthIs = pthRoot / f"{strLibrary}{strEnd}"
            if pthIs.is_file() and (pthRoot / strNeeds).exists():
                return pthIs
    return None


def _notes(pthOwn: Path) -> dict[str, str]:
    """Which one came, and its version."""
    varNotes = read_json(pthOwn / _NOTES)
    return varNotes if isinstance(varNotes, dict) else {}


def there(pthRoot: Path, pthOwn: Path) -> Mod | None:
    """The loader that can be turned off, or nothing."""
    pthIs = _door(pthRoot)
    if pthIs is None:
        return None
    strName = "Carbon" if (pthRoot / "carbon" / "managed").is_dir() else "BepInEx"
    return Mod(strName, pthIs, pthIs.suffix != OFF, 0, _notes(pthOwn).get(strName, ""))


def surroundings(pthRoot: Path, dicHas: Mapping[str, str]) -> dict[str, str]:
    """What a server on Linux has to be told, so that its loader comes along. These are the words of their own scripts."""
    pthDoor = _door(pthRoot) if LINUX else None
    if pthDoor is None or pthDoor.suffix == OFF:
        return {}
    strNeeds = next(strOne for strDoor, strOne in _DOORS if pthRoot / strDoor == pthDoor and (pthRoot / strOne).exists())
    lstPlaces = [str(pthDoor.parent)]
    if (pthRust := pthRoot / "RustDedicated_Data/Plugins/x86_64").is_dir():
        lstPlaces.append(str(pthRust))
    lstPlaces.append(dicHas.get("LD_LIBRARY_PATH") or os.environ.get("LD_LIBRARY_PATH", ""))
    return {
        "TERM": "xterm",
        "DOORSTOP_ENABLED": "1",
        "DOORSTOP_TARGET_ASSEMBLY": str(pthRoot / strNeeds),
        "LD_PRELOAD": str(pthDoor),
        "LD_LIBRARY_PATH": ":".join(strOne for strOne in lstPlaces if strOne),
    }


def _oxide() -> str:
    """Its newest version."""
    dicSaid = fetch_json("https://umod.org/games/rust/latest.json")
    strVersion = str(dicSaid.get("version") or "") if isinstance(dicSaid, dict) else ""
    if not re.fullmatch(r"\d+(\.\d+){1,3}", strVersion):
        raise DownloadError("uMod gave an answer this app does not understand.")
    return strVersion


def _mark(pthRoot: Path) -> str:
    """How the file of the game looks that Oxide changed. Another look means that the game was updated."""
    objIs = (pthRoot / _CHANGED).stat()
    return f"{objIs.st_size} {objIs.st_mtime_ns}"


def _into(pthFrom: Path, pthRoot: Path) -> None:
    """Moves every file to its place. Settings that are there already stay."""
    for pthFile in [pthOne for pthOne in pthFrom.rglob("*") if pthOne.is_file()]:
        pthPart = pthFile.relative_to(pthFrom)
        pthTo = pthRoot / pthPart
        if pthTo.exists() and {"config", "configs"} & set(pthPart.parts):
            continue
        pthTo.parent.mkdir(parents=True, exist_ok=True)
        os.replace(pthFile, pthTo)


def bring(strName: str, strGame: str, pthRoot: Path, pthOwn: Path, objTask: Task) -> None:
    """Gets one of them into the folder of a server that is closed."""
    pthWork, strVersion = pthRoot / ".outpost-loader", ""
    if (pthIs := _door(pthRoot)) is not None and pthIs.suffix == OFF:
        raise DownloadError(f"Turn {strName} on first.")
    try:
        if strName == "BepInEx":
            dicNew = newest(PACKS[strGame].strLoader)
            pthIn, strVersion = opened(dicNew, pthWork, objTask), str(dicNew.get("version_number") or "")
            # Everything lies in a folder of the package. What is beside it only tells about it.
            pthIn = next((pthOne.parent for pthOne in pthIn.rglob("BepInEx") if pthOne.is_dir()), pthIn)
            _into(pthIn, pthRoot)
            (pthRoot / "BepInEx" / "plugins").mkdir(exist_ok=True)
        else:
            shutil.rmtree(pthWork, ignore_errors=True)
            pthWork.mkdir(parents=True)
            if strName == "Oxide":
                strVersion = _oxide()
                strFile = "Oxide.Rust.zip" if WINDOWS else "Oxide.Rust-linux.zip"
                strFrom = f"{_OXIDE}{strVersion}/{strFile}"
            else:
                strFile = "Carbon.Windows.Release.zip" if WINDOWS else "Carbon.Linux.Release.tar.gz"
                strFrom = f"{_CARBON}{strFile}"
            download(strFrom, pthWork / strFile, objTask, strName=strName)
            unpack(pthWork / strFile, pthWork / "in")
            _into(pthWork / "in", pthRoot)
            (pthRoot / strName.lower() / "plugins").mkdir(parents=True, exist_ok=True)
        pthOwn.mkdir(parents=True, exist_ok=True)
        dicNotes = {strName: strVersion} | ({"mark": _mark(pthRoot)} if strName == "Oxide" else {})
        write_json(pthOwn / _NOTES, dicNotes)
    finally:
        shutil.rmtree(pthWork, ignore_errors=True)


def newer(strGame: str, pthRoot: Path, pthOwn: Path) -> str:
    """The name of the loader that came from here, when there is a newer one. Carbon updates itself at each start."""
    dicNotes = _notes(pthOwn)
    if dicNotes.get("BepInEx") and strGame in PACKS and _door(pthRoot) is not None:
        return "BepInEx" if newest(PACKS[strGame].strLoader).get("version_number") != dicNotes["BepInEx"] else ""
    return "Oxide" if dicNotes.get("Oxide") and _oxide() != dicNotes["Oxide"] else ""


def again(pthRoot: Path, pthOwn: Path, objTask: Task) -> None:
    """Puts Oxide back after an update of the game took it away."""
    dicNotes = _notes(pthOwn)
    if dicNotes.get("Oxide") and (pthRoot / _CHANGED).is_file() and _mark(pthRoot) != dicNotes.get("mark"):
        bring("Oxide", "rust", pthRoot, pthOwn, objTask)
