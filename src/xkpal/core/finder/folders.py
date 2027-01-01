"""The folders where people usually put a server, and a walk through all of them for whoever wants that."""

from __future__ import annotations

import os
import re
import time
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from pathlib import Path

import psutil

from ..layout import MAC, WINDOWS

# A folder with one of these in it is worth a look.
_MARKS = {"palserver.exe", "palserver.sh", "steamcmd.exe", "steamcmd.sh"}
# Words in the names of folders that people and other programs keep servers in.
_HOPEFUL = re.compile(
    r"pal|steam|server|game|gsm|\bamp|ampdata|instance|volume|pterodactyl|pelican|docker|apps|common|2394010", re.IGNORECASE
)
# What is inside these can have any name, such as a number.
_FULL = re.compile(
    r"^(?:\.?ampdata\w*|instances|volumes|common|apps|(?:my |dedicated |game)?\s?(?:games?|servers?))$", re.IGNORECASE
)
# Nobody keeps a server here, and some of these never end.
_SKIP = {
    *("$recycle.bin", "$windows.~bt", "windows", "windows.old", "winsxs", "system volume information", "recovery"),
    *("proc", "sys", "dev", "run", "lost+found", "snap", "temp", "tmp", "cache", ".cache", "node_modules", ".git"),
    *("__pycache__", "site-packages", ".trash", ".trashes", ".snapshots", "library", "system", "private", "cores"),
    # Copies that this app makes inside the server's folder.
    *("test-run", "kept-versions"),
}
_DEEPEST = 7
_MOST, _LONGEST = 6000, 8.0
_FAR = {"nfs", "nfs4", "cifs", "smb3", "smbfs", "sshfs", "fuse.sshfs", "fuse.rclone", "webdav", "davfs", "afpfs", "9p"}
_UNREAL = {"squashfs", "tmpfs", "devtmpfs", "overlay", "iso9660", "udf", "autofs", "proc", "sysfs", "nsfs", "ramfs"}


def usual(*, blnAll: bool = False) -> Iterator[Path]:
    """The folders that are usual, in a few seconds at most. ``blnAll`` also gives those without Palworld or SteamCMD."""
    dblEnd = time.monotonic() + _LONGEST

    def seen(intFolders: int, _pthNow: Path) -> bool:
        """Ends the search when it takes too long."""
        return intFolders < _MOST and time.monotonic() < dblEnd

    yield from _walk(_starts(), seen, blnAll=False, blnEach=blnAll)


def everywhere(fncSeen: Callable[[int, Path], None]) -> Iterator[Path]:
    """Every folder of every drive in this computer, except the system's own. ``fncSeen`` may end it with an exception."""

    def seen(intFolders: int, pthNow: Path) -> bool:
        """Tells how far it is, not more often than somebody can read."""
        if intFolders % 500 == 0:
            fncSeen(intFolders, pthNow)
        return True

    yield from _walk([*drives(), Path.home()], seen, blnAll=True)


def drives() -> list[Path]:
    """The drives in this computer. The ones of other computers are left alone, because they are slow."""
    lstFound = []
    for objDrive in psutil.disk_partitions(all=False):
        strKind = objDrive.fstype.lower()
        if WINDOWS:
            if any(strWord in objDrive.opts for strWord in ("fixed", "removable")) and strKind:
                lstFound.append(Path(objDrive.mountpoint))
        elif strKind not in _FAR | _UNREAL and not objDrive.mountpoint.startswith(("/boot", "/snap", "/System")):
            lstFound.append(Path(objDrive.mountpoint))
    return lstFound


def _starts() -> list[Path]:
    """Where the search begins."""
    pthHome = Path.home()
    lstStarts = [pthHome, *(pthHome / strName for strName in ("Desktop", "Documents", "Downloads"))]
    if WINDOWS:
        tupNames = ("ProgramFiles", "ProgramFiles(x86)", "ProgramData", "PUBLIC", "LOCALAPPDATA")
        lstStarts += [Path(os.environ[strName]) for strName in tupNames if os.environ.get(strName)]
        return [*drives(), *lstStarts]
    if MAC:
        return [*lstStarts, Path("/Users/Shared"), Path("/Volumes")]
    lstStarts += [Path("/"), *map(Path, ("/opt", "/srv", "/home", "/mnt", "/var/opt"))]
    lstStarts += [Path(f"/var/lib/{strPanel}/volumes") for strPanel in ("pterodactyl", "pelican")]
    lstStarts += [Path("/home/amp/.ampdata/instances"), Path("/home/amp/.ampdata/Instances")]
    return [*lstStarts, *(pthDrive for pthDrive in drives() if pthDrive != Path("/"))]


def _walk(
    lstStarts: Iterable[Path], fncGoOn: Callable[[int, Path], bool], *, blnAll: bool, blnEach: bool = False
) -> Iterator[Path]:
    """Looks into folders, the nearest ones first, and gives those with a server or SteamCMD in them, or each one.

    Without ``blnAll`` only the first level is looked at in full. Below that, a folder needs a name that gives hope.
    """
    setSeen: set[str] = set()
    lstNext = deque((pthStart, 0) for pthStart in lstStarts)
    while lstNext:
        pthNow, intDeep = lstNext.popleft()
        strKey = os.path.normcase(pthNow)
        if strKey in setSeen:
            continue
        setSeen.add(strKey)
        if not fncGoOn(len(setSeen), pthNow):
            return
        lstInside, blnMarked, blnServer = _inside(pthNow)
        if blnMarked or blnEach:
            yield pthNow
        # A server has nothing more to find in it, but SteamCMD keeps servers below itself.
        if blnServer or (not blnAll and intDeep >= _DEEPEST):
            continue
        blnFull = intDeep == 0 or _FULL.match(pthNow.name) is not None
        for strName in lstInside:
            if blnAll or blnFull or _HOPEFUL.search(strName):
                lstNext.append((pthNow / strName, intDeep + 1))


def _inside(pthFolder: Path) -> tuple[list[str], bool, bool]:
    """The folders inside a folder, if something is in it that is worth a look, and if that is a server."""
    lstFolders, blnMarked, blnServer = [], False, False
    try:
        with os.scandir(pthFolder) as lstEntries:
            for objEntry in lstEntries:
                strLowered = objEntry.name.lower()
                if strLowered in _MARKS:
                    blnMarked = True
                    blnServer = blnServer or strLowered.startswith("palserver")
                # Links are not followed, because they can lead around in a circle.
                elif strLowered not in _SKIP and objEntry.is_dir(follow_symlinks=False) and not objEntry.is_junction():
                    lstFolders.append(objEntry.name)
    except OSError:
        pass
    return lstFolders, blnMarked, blnServer
