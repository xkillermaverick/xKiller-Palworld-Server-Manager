"""A server that another program starts, stops and brings back. This app asks that program instead of doing it itself."""

from __future__ import annotations

import contextlib
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

import psutil

from ..layout import LINUX, WINDOWS, ServerLayout
from ..process import LaunchError, ServerProcess, Usage
from ..settings import LaunchSettings, WaySettings
from ..steamcmd import SteamCmd
from ..tasks import Task
from .base import WayError
from .keeper import Keeper, Phase
from .panels import Amp, Panel
from .services import LinuxGsm, OtherContainer, Systemd, WindowsService

_FRESH = 5.0


@dataclass(frozen=True, slots=True)
class Kind:
    """One kind of program that can look after a server."""

    strId: str
    strTitle: str
    strHelp: str
    # What this app has to know to ask it: an address and a user, an address and a key, or nothing.
    strNeeds: str = ""


KINDS = tuple(
    objKind
    for objKind, blnHere in (
        (
            Kind(
                "amp",
                "AMP",
                "The panel by CubeCoders. Give this app a user of its own there, with only this server.",
                "user",
            ),
            True,
        ),
        (Kind("panel", "Pelican or Pterodactyl", "Make a key on your account page of the panel.", "key"), True),
        (Kind("container", "Your own container", "One you made yourself, for example with Docker Compose."), True),
        (Kind("systemd", "systemd", "A service of Linux."), LINUX),
        (Kind("linuxgsm", "LinuxGSM", "The script pwserver."), LINUX),
        (Kind("service", "Windows service", "Made with NSSM, WinSW or another tool."), WINDOWS),
    )
    if blnHere
)


def keeper(objWay: WaySettings, strPassword: str = "") -> Keeper:
    """The program that looks after the server, from the settings."""
    strId = objWay.strKept.strip()
    match objWay.strKeeper:
        case "amp":
            return Amp(objWay.strUrl, objWay.strUser, strPassword, strId)
        case "panel":
            return Panel(objWay.strUrl, strPassword, strId)
        case "container":
            return OtherContainer(strId, objWay.strTool)
        case "linuxgsm":
            return LinuxGsm(strId)
        case "service":
            return WindowsService(strId)
    return Systemd(strId)


class KeptServer(ServerProcess):
    """The server in one folder, while somebody else starts it."""

    blnKept = True
    dblPatience = 120.0

    def __init__(self, objLayout: ServerLayout, pthLogFolder: Path, objKeeper: Keeper) -> None:
        """Looks after the server through this program."""
        super().__init__(objLayout, pthLogFolder)
        self.objKeeper = objKeeper
        self.pthLogFile = objKeeper.log_file() or pthLogFolder / "kept-server.log"
        self._enmPhase = Phase.UNKNOWN
        self._dblAskedAt = 0.0
        self.strTrouble = ""

    def phase(self, *, blnNow: bool = False) -> Phase:
        """What the other program says, asked again only when the last answer is old."""
        if blnNow or time.monotonic() - self._dblAskedAt > _FRESH:
            try:
                self._enmPhase, self.strTrouble = self.objKeeper.phase(), ""
            except LaunchError as excError:
                self._enmPhase, self.strTrouble = Phase.UNKNOWN, str(excError)
            self._dblAskedAt = time.monotonic()
        return self._enmPhase

    def running(self) -> bool:
        """The server's own program says it best. When it is out of sight, the other program is asked."""
        return self.find() is not None or self.phase() in (Phase.RUNNING, Phase.STOPPING)

    def problem(self) -> str:
        """Why the other program cannot be asked, or nothing."""
        return self.objKeeper.problem()

    def install(self, objSteam: SteamCmd, objTask: Task, fncLine: Callable[[str], None]) -> None:
        """Lets the other program update the server when it does that itself."""
        objTask.update(f"Asking {self.objKeeper.strTitle} for the update")
        if not self.objKeeper.update():
            super().install(objSteam, objTask, fncLine)
            return
        if self.objKeeper.blnDistant:
            objTask.sleep(5)
            while self.phase(blnNow=True) is Phase.WORKING:
                objTask.sleep(3)

    def start(
        self, objLaunch: LaunchSettings, *, blnMapData: bool = False, dicEnvironment: Mapping[str, str] | None = None
    ) -> None:
        """Lets the other program start the server, with the start options that are set there."""
        if self.running():
            raise LaunchError("The server is already running.")
        self._prcChild = None
        self.objKeeper.start()
        self._dblAskedAt = 0.0

    def close(self) -> None:
        """Lets the other program stop the server, so that it does not bring it back."""
        self.objKeeper.stop()
        self._dblAskedAt = 0.0

    def kill(self) -> None:
        """Lets the other program end the server. What is left of it after that is ended here."""
        try:
            self.objKeeper.kill()
        except WayError:
            if self.find() is None:
                raise
        self._dblAskedAt = 0.0
        if not self.wait_gone(15) and self.find() is not None:
            super().kill()

    def usage(self) -> Usage | None:
        """Measured here when the server's program can be seen, and asked for otherwise."""
        if (objUsage := super().usage()) is not None:
            return objUsage
        return (self.objKeeper.objUsage or Usage(0.0, 0)) if self.running() else None

    def freshen_log(self) -> None:
        """Copies what the server wrote into a file that the console can read."""
        if self.objKeeper.log_file() is not None or self.pthLogFile is None:
            return
        try:
            strText = self.objKeeper.log()
        except LaunchError:
            return
        if not strText.strip():
            return
        with contextlib.suppress(OSError):
            self.pthLogFile.parent.mkdir(parents=True, exist_ok=True)
            strBefore = self.pthLogFile.read_text(encoding="utf-8", errors="replace") if self.pthLogFile.is_file() else ""
            strNew = _only_new(strBefore, strText)
            if len(strBefore) > 2_000_000:
                self.pthLogFile.write_text(strText + "\n", encoding="utf-8")
            elif strNew:
                with self.pthLogFile.open("a", encoding="utf-8") as filLog:
                    filLog.write(strNew + "\n")

    def apply_limits(self, objLaunch: LaunchSettings) -> None:
        """Cores and priority are set in the other program."""


def _only_new(strBefore: str, strText: str) -> str:
    """The lines that were not there yet. Other programs give their last lines again each time they are asked."""
    lstBefore, lstNow = strBefore.splitlines(), strText.splitlines()
    for intSame in range(min(len(lstBefore), len(lstNow)), 0, -1):
        if lstBefore[-intSame:] == lstNow[:intSame]:
            return "\n".join(lstNow[intSame:])
    return "\n".join(lstNow)


def find_keepers(strFolder: str) -> list[tuple[str, str, str]]:
    """Programs on this computer that already look after the server in one folder: the kind, its name, and a title."""
    lstFound: list[tuple[str, str, str]] = []
    for objKind in KINDS:
        if objKind.strNeeds:
            continue
        with contextlib.suppress(LaunchError, OSError, psutil.Error):
            lstFound += [
                (objKind.strId, objFound.strId, f"{objKind.strTitle}: {objFound.strTitle}")
                for objFound in keeper(WaySettings(strKeeper=objKind.strId)).find(strFolder)
            ]
    return lstFound
