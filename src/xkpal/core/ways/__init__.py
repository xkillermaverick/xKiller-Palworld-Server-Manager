"""How the server runs: as a plain program, with Wine, in a container, or kept by another program.

The server's folder always stays on this computer's disk. That way settings, worlds, backups and mods work the same,
whatever runs the server. Each way is a ``ServerProcess`` that changes only what is different.
"""

from __future__ import annotations

import platform
from pathlib import Path

from ..layout import CAN_HOST, LINUX, MAC, WINDOWS, ServerLayout
from ..process import ServerProcess
from ..settings import WaySettings
from ..steamcmd import SteamCmd
from .base import WayError
from .choices import WAYS, Way
from .keeper import Keeper, Phase
from .kept import KeptServer, keeper

__all__ = [
    "WAYS",
    "Keeper",
    "Phase",
    "Way",
    "WayError",
    "can_host",
    "guess",
    "keeper",
    "layout",
    "leave_sandbox",
    "make",
    "steamcmd",
]


def can_host(objWay: WaySettings) -> bool:
    """Says if this computer can run a server this way."""
    return CAN_HOST or objWay.strWay in ("container", "wine")


def layout(pthRoot: Path, objWay: WaySettings) -> ServerLayout:
    """The folder, read as the kind of server that runs there. Wine runs the one for Windows, a container the other."""
    objLinux, objWindows = ServerLayout(pthRoot, False), ServerLayout(pthRoot, True)
    if objWay.strWay == "container":
        return objLinux
    if objWay.strWay == "wine":
        return objWindows
    if objWay.strWay == "kept" and not WINDOWS:
        # Somebody else's Wine or container can hold either of them.
        return objWindows if objWindows.installed and not objLinux.installed else objLinux
    return ServerLayout(pthRoot)


def make(objLayout: ServerLayout, objWay: WaySettings, pthData: Path, pthLogs: Path, strPassword: str = "") -> ServerProcess:
    """The server in one folder, run the way the user chose."""
    objMade: ServerProcess
    if objWay.strWay == "container":
        from .container import ContainerServer

        objMade = ContainerServer(objLayout, pthLogs, objWay)
    elif objWay.strWay == "kept":
        objMade = KeptServer(objLayout, pthLogs, keeper(objWay, strPassword))
    elif objWay.strWay == "wine" and not WINDOWS:
        from .wine import WineServer

        objMade = WineServer(objLayout, pthLogs, objWay, pthData)
    else:
        objMade = ServerProcess(objLayout, pthLogs)
    if objWay.blnSandbox and objWay.strWay in ("direct", "wine"):
        from .sandbox import fence_in

        fence_in(objMade)
    return objMade


def leave_sandbox(pthRoot: Path) -> None:
    """Gives the server's folder its usual protection back."""
    from .sandbox import take_down

    take_down(pthRoot)


def steamcmd(pthFolder: Path, objWay: WaySettings) -> SteamCmd:
    """Valve's downloader. With a container on a Mac or an ARM processor, the one in the image does the work."""
    if objWay.strWay == "container" and (MAC or (LINUX and arm())):
        from .container import SteamInside

        return SteamInside(pthFolder)
    return SteamCmd(pthFolder)


def guess(pthRoot: Path, objWay: WaySettings) -> str:
    """The way that fits a folder, when the way chosen now cannot run what is in it."""
    if layout(pthRoot, objWay).installed:
        return objWay.strWay
    if not WINDOWS and ServerLayout(pthRoot, True).installed:
        return "wine"
    if (WINDOWS or MAC) and ServerLayout(pthRoot, False).installed:
        return "container"
    return "direct" if ServerLayout(pthRoot).installed else ""


def arm() -> bool:
    """Says if this computer has an ARM processor, on which the server only runs through a translator."""
    return platform.machine().lower() in ("arm64", "aarch64")
