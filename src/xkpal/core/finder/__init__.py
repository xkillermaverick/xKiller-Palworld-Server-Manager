"""Finds Palworld servers and SteamCMD on this computer, so that nobody has to type where they are.

What is quick to ask comes first: running programs and Steam. Then come the folders people usually choose (folders.py),
and what the system itself remembers about programs, such as services, planned tasks, firewall rules, shortcuts and the
index of its search (traces.py). Every place is checked before it counts. Nothing is changed, and nothing leaves the
computer.
"""

from __future__ import annotations

import contextlib
import logging
import os
import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path

from ..layout import COPY_FOLDER, WINDOWS, ServerLayout, steam_libraries
from ..signer import signed_by
from ..tasks import Task
from ..versions import FOLDER as OLD_VERSIONS
from . import folders, traces

logApp = logging.getLogger(__name__)

VALVE = "Valve"
STEAM, RUNNING = "Steam", "Running now"
# Whose folder it is, from a word in its path. These programs start and update the server themselves.
_OWNERS = (("ampdata", "AMP"), ("pterodactyl", "Pterodactyl"), ("pelican", "Pelican"), ("windowsgsm", "WindowsGSM"))
# Copies this app made itself are not another server.
_COPIES = (COPY_FOLDER, OLD_VERSIONS)
# How many folders above a file can still be the one that is meant. The server's own program is four folders down.
_ABOVE = 6

Trace = tuple[Path, str]


@dataclass(frozen=True, slots=True)
class Place:
    """One server that was found, and what helps to tell it from another one."""

    pthFolder: Path
    strWhere: str = ""
    # When its newest world was saved, or 0 when there is none yet.
    dblPlayed: float = 0.0


@dataclass(slots=True)
class Findings:
    """Everything that was found."""

    lstServers: list[Place] = field(default_factory=list)
    lstSteamCmd: list[Path] = field(default_factory=list)


def is_server(pthFolder: Path) -> bool:
    """Says if a complete server is in a folder, for Windows or for Linux."""
    return any(ServerLayout(pthFolder, blnWindows).installed for blnWindows in (WINDOWS, not WINDOWS))


def is_steamcmd(pthFolder: Path) -> bool:
    """Says if SteamCMD for this system is in a folder."""
    return (pthFolder / ("steamcmd.exe" if WINDOWS else "steamcmd.sh")).is_file()


def look(pthOwn: Path | None = None) -> Findings:
    """Looks everywhere that is quick, which takes a few seconds. The SteamCMD in ``pthOwn``, this app's folder, is left out."""
    lstTurns: tuple[Callable[[], Iterable[Trace]], ...] = (
        traces.running,
        _steam,
        lambda: ((pthFolder, "") for pthFolder in folders.usual()),
        *traces.MEMORY,
    )
    return _gather(lstTurns, pthOwn)


def look_everywhere(objTask: Task, pthOwn: Path | None = None) -> Findings:
    """Looks through every folder of every drive in this computer. This can take minutes and can be cancelled."""

    def seen(intFolders: int, pthNow: Path) -> None:
        """Says how far it is, and stops when somebody cancels."""
        objTask.update(f"{intFolders:,} folders, now in {pthNow.anchor or pthNow}")
        objTask.check()

    return _gather((lambda: ((pthFolder, "") for pthFolder in folders.everywhere(seen)),), pthOwn)


def _gather(lstTurns: Iterable[Callable[[], Iterable[Trace]]], pthOwn: Path | None) -> Findings:
    """Asks one source after the other and keeps every real place once."""
    objFindings, setSeen = Findings(), set[str]()
    for fncTurn in lstTurns:
        dblBegan = time.monotonic()
        try:
            for pthTrace, strWhere in fncTurn():
                for pthFolder in _around(pthTrace):
                    _keep(objFindings, setSeen, pthFolder, strWhere, pthOwn)
        except (OSError, ValueError) as excError:
            # One source that cannot be asked does not end the search.
            logApp.info("A place to look for servers was left out: %s", excError)
        logApp.debug("Looked with %s for %.1f seconds", fncTurn, time.monotonic() - dblBegan)
    objFindings.lstServers.sort(key=lambda objPlace: (objPlace.strWhere != RUNNING, -objPlace.dblPlayed))
    return objFindings


def _steam() -> Iterator[Trace]:
    """The servers that were installed with Steam."""
    for pthLibrary in steam_libraries():
        yield pthLibrary / "steamapps" / "common" / "PalServer", STEAM


def _around(pthTrace: Path) -> Iterator[Path]:
    """A place, the folders above it, and where SteamCMD puts a server when nobody says where."""
    yield pthTrace
    yield from list(pthTrace.parents)[:_ABOVE]
    if is_steamcmd(pthTrace):
        yield pthTrace / "steamapps" / "common" / "PalServer"


def _keep(objFindings: Findings, setSeen: set[str], pthFolder: Path, strWhere: str, pthOwn: Path | None) -> None:
    """Checks one folder and writes it down when something is in it."""
    if not pthFolder.is_absolute() or pthFolder == Path(pthFolder.anchor):
        return
    strKey = os.path.normcase(pthFolder)
    if strKey in setSeen:
        return
    setSeen.add(strKey)
    with contextlib.suppress(OSError):
        blnServer, blnSteam = is_server(pthFolder), is_steamcmd(pthFolder)
        if not (blnServer or blnSteam):
            return
        # The same folder can have two names, for example through a link.
        pthReal = pthFolder.resolve()
        strReal = os.path.normcase(pthReal)
        if strReal != strKey and strReal in setSeen:
            return
        setSeen.add(strReal)
        if blnServer and not any(strPart in _COPIES for strPart in pthReal.parts):
            objFindings.lstServers.append(Place(pthFolder, strWhere or _owner(pthReal), _played(pthReal)))
        blnOwn = pthOwn is not None and pthReal.is_relative_to(pthOwn.resolve())
        if blnSteam and not blnOwn and not _owner(pthReal) and usable(pthReal):
            objFindings.lstSteamCmd.append(pthFolder)


def _owner(pthFolder: Path) -> str:
    """The program that looks after a folder, as far as its path tells."""
    strPath = str(pthFolder).lower()
    return next((strTitle for strWord, strTitle in _OWNERS if strWord in strPath), "")


def _played(pthFolder: Path) -> float:
    """When the newest world in a server was saved."""
    dblNewest = 0.0
    for pthWorld in ServerLayout(pthFolder).worlds.glob("*/Level.sav"):
        with contextlib.suppress(OSError):
            dblNewest = max(dblNewest, pthWorld.stat().st_mtime)
    return dblNewest


def usable(pthFolder: Path) -> bool:
    """Says if this app may use a SteamCMD it did not download itself.

    It updates itself, so its folder has to be writable. It also must be Valve's, because it is started without a
    question: signed by Valve on Windows, and out of reach of other users elsewhere.
    """
    if not os.access(pthFolder, os.W_OK):
        return False
    if WINDOWS:
        return signed_by(pthFolder / "steamcmd.exe", VALVE)
    for pthPart in (pthFolder, pthFolder / "steamcmd.sh"):
        objState = pthPart.stat()
        if objState.st_uid not in (0, os.geteuid()) or objState.st_mode & 0o002:
            return False
    return True
