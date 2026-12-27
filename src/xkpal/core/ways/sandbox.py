"""Keeps the server away from the rest of the computer, for people who do not want a whole container.

A server that players from the internet talk to, with mods that somebody else wrote, has no business in the user's
files. On Linux the small program Bubblewrap shows the server only its own folder and the parts of the system it needs.
On Windows the server gets a pass with fewer rights, with which it can change nothing outside its own folder.
"""

from __future__ import annotations

from pathlib import Path
from typing import IO

from ..layout import LINUX, WINDOWS
from ..process import Child, ServerProcess
from .base import WayError, ask, last_line, program

# Parts of Linux every program needs. They can be read and never changed. What does not exist is left out.
_READABLE = (
    "/usr",
    "/bin",
    "/sbin",
    "/lib",
    "/lib32",
    "/lib64",
    "/etc",
    "/sys",
    "/opt",
    "/nix/store",
    "/run/systemd/resolve",
)

# Both exist only inside the fence. They are empty at each start and nobody else can see them.
_TEMP = "/tmp"  # noqa: S108
_HOME = f"{_TEMP}/home"


def why_not() -> str:
    """Why there is no fence on this computer, or nothing."""
    return "" if LINUX or WINDOWS else "A Mac has no fence that programs may use. A container does the same job there."


def fence_in(objServer: ServerProcess) -> None:
    """Puts the fence around a server."""
    from .wine import WineServer

    lstMore = [objServer.pthPrefix] if isinstance(objServer, WineServer) else []
    strWine = objServer.strWine if isinstance(objServer, WineServer) else ""
    if WINDOWS:
        from .lowrights import LowRights

        objServer.objFence = LowRights(objServer.objLayout.pthRoot)
    else:
        objServer.objFence = Bubble(objServer.objLayout.pthRoot, lstMore, strWine)


def wine_places(pthWine: Path) -> list[str]:
    """What has to be shown of a Wine or Proton that somebody put outside the system's own folders."""
    lstPlaces: list[str] = []
    pthReal = pthWine.resolve()
    # Its own folder holds bin and lib. A home folder is never shown, only the part with the program.
    pthOwn = pthReal.parent.parent
    pthNeeded = pthReal.parent if Path.home().resolve().is_relative_to(pthOwn) else pthOwn
    for pthPlace in (pthNeeded, pthWine):
        blnSeen = any(pthPlace.is_relative_to(strSeen) for strSeen in (*_READABLE, *lstPlaces))
        if not blnSeen:
            lstPlaces.append(str(pthPlace))
    return lstPlaces


class Bubble:
    """The fence on Linux. The server sees no other programs, no home folder and no other disks."""

    def __init__(self, pthServer: Path, lstMore: list[Path], strWine: str = "") -> None:
        """Knows which folders the server may write in."""
        self.pthServer = pthServer
        self.lstMore = lstMore
        self.strWine = strWine
        self.strProgram = program("bwrap") if LINUX else ""

    def problem(self) -> str:
        """Tries it once with a program that does nothing, because some systems do not allow it."""
        if strReason := why_not():
            return strReason
        if not self.strProgram:
            return (
                "The sandbox needs Bubblewrap, which is not on this computer yet. Server setup, How it runs can install it."
            )
        lstTry = [self.strProgram, "--ro-bind", "/", "/", "--dev", "/dev", "--proc", "/proc", "--unshare-pid", "true"]
        try:
            intCode, strOutput = ask(lstTry)
        except WayError as excError:
            return str(excError)
        if intCode:
            return (
                f"This Linux does not allow the sandbox: {last_line(strOutput)}. On Ubuntu, the package apparmor-profiles "
                "and its rule bwrap-userns-restrict allow it. A container works without that."
            )
        return ""

    def wrap(self, lstCommand: list[str], dicExtra: dict[str, str]) -> tuple[list[str], dict[str, str]]:
        """Builds the fence out of the folders the server may see."""
        strRoot = str(self.pthServer.resolve())
        lstFence = [self.strProgram, "--unshare-pid", "--unshare-ipc", "--unshare-uts", "--new-session"]
        lstFence += ["--hostname", "palworld", "--cap-drop", "ALL"]
        for strPlace in _READABLE:
            # A link like /lib to /usr/lib is made again as a link, so that everything is found where it always is.
            if Path(strPlace).is_symlink():
                lstFence += ["--symlink", str(Path(strPlace).readlink()), strPlace]
            else:
                lstFence += ["--ro-bind-try", strPlace, strPlace]
        lstFence += ["--proc", "/proc", "--dev", "/dev", "--tmpfs", _TEMP, "--tmpfs", "/home", "--dir", _HOME]
        lstFence += ["--setenv", "HOME", _HOME, "--setenv", "XDG_RUNTIME_DIR", _HOME]
        for strName in ("DBUS_SESSION_BUS_ADDRESS", "SSH_AUTH_SOCK", "XAUTHORITY", "DISPLAY", "WAYLAND_DISPLAY"):
            lstFence += ["--unsetenv", strName]
        if self.strWine:
            for strPlace in wine_places(Path(self.strWine)):
                lstFence += ["--ro-bind-try", strPlace, strPlace]
        pthSteam = Path.home() / ".steam" / "sdk64" / "steamclient.so"
        if pthSteam.is_file():
            lstFence += ["--ro-bind", str(pthSteam.resolve()), f"{_HOME}/.steam/sdk64/steamclient.so"]
        for pthFolder in (self.pthServer, *self.lstMore):
            pthFolder.mkdir(parents=True, exist_ok=True)
            lstFence += ["--bind", str(pthFolder.resolve()), str(pthFolder)]
            if str(pthFolder) != str(pthFolder.resolve()):
                lstFence += ["--bind", str(pthFolder.resolve()), str(pthFolder.resolve())]
        lstFence += ["--chdir", strRoot]
        for strName, strValue in dicExtra.items():
            lstFence += ["--setenv", strName, strValue]
        return [*lstFence, "--", *lstCommand], {}

    def launch(self, lstCommand: list[str], pthFolder: Path, dicExtra: dict[str, str], filOutput: IO[bytes]) -> Child | None:
        """The command does everything here."""
        return None


def take_down(pthServer: Path) -> None:
    """Closes the server's folder again for programs with few rights, after the sandbox was switched off on Windows."""
    if WINDOWS and pthServer.is_dir():
        from .lowrights import mark_folder

        mark_folder(pthServer, "medium")
