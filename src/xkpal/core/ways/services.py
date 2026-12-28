"""Programs on this computer that look after a server: systemd, LinuxGSM, a Windows service, or somebody's container."""

from __future__ import annotations

import os
import re
import subprocess
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psutil

from ..layout import LINUX, WINDOWS, of_windows
from ..process import Usage
from .base import WayError, ask, last_line
from .container import Tool, find_tool, game_inside, started, tidy_name
from .keeper import Found, Keeper, Phase

_UNIT_PLACES = ("/etc/systemd/system", "/usr/local/lib/systemd/system", "/run/systemd/generator")
_OWN_UNITS = "~/.config/systemd/user"
_OWN = "user:"
_UNIT = re.compile(r"[a-zA-Z0-9:_.@\\-]{1,200}\.service")
_LINES = 300


def _is_about(strText: str, strFolder: str) -> bool:
    """Says if a file about a service names the server's folder, or a Palworld server when there is no folder."""
    if strFolder:
        return strFolder.rstrip("/\\").lower() in strText.lower().replace("\\\\", "\\")
    return "palserver" in strText.lower() or "palworld" in strText.lower()


class Systemd(Keeper):
    """A service of Linux, for the whole computer or for one user."""

    strTitle = "systemd"

    def problem(self) -> str:
        """Services like this exist only on Linux."""
        if not LINUX or not Path("/run/systemd/system").is_dir():
            return "This computer does not use systemd."
        if self.strId and not _UNIT.fullmatch(self.strId.removeprefix(_OWN)):
            return "That is not the name of a service."
        return super().problem()

    def find(self, strFolder: str = "") -> list[Found]:
        """The services whose file names the server's folder."""
        lstFound: list[Found] = []
        for strPlace, strMark in (*((strPlace, "") for strPlace in _UNIT_PLACES), (_OWN_UNITS, _OWN)):
            for pthUnit in sorted(Path(strPlace).expanduser().glob("*.service")):
                try:
                    strText = pthUnit.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                if _is_about(strText, strFolder):
                    strDetail = "Of this user" if strMark else "Of the whole computer"
                    lstFound.append(Found(strMark + pthUnit.name, pthUnit.stem, strDetail))
        return lstFound

    def _words(self, strProgram: str, *tupMore: str) -> list[str]:
        """A command for this service."""
        lstOwn = ["--user"] if self.strId.startswith(_OWN) else []
        return [strProgram, *lstOwn, *tupMore, self.strId.removeprefix(_OWN)]

    def phase(self) -> Phase:
        """What systemd says about it."""
        _, strOutput = ask(self._words("systemctl", "is-active"))
        return {
            "active": Phase.RUNNING,
            "activating": Phase.STARTING,
            "reloading": Phase.RUNNING,
            "deactivating": Phase.STOPPING,
            "inactive": Phase.STOPPED,
            "failed": Phase.STOPPED,
        }.get(last_line(strOutput), Phase.UNKNOWN)

    def _order(self, strOrder: str) -> None:
        """Starts or stops it. Linux itself asks for the password when that is needed."""
        lstCommand = self._words("systemctl", strOrder)
        intCode, strOutput = ask(lstCommand, dblLimit=300)
        if intCode:
            if "authentication" in strOutput.lower() or "access denied" in strOutput.lower():
                raise WayError(
                    f"This needs the password of the computer. Open a terminal and run: sudo {' '.join(lstCommand)}"
                )
            raise WayError(f"systemd could not {strOrder} the service: {last_line(strOutput)}")

    def start(self) -> None:
        """Starts the service."""
        self._order("start")

    def stop(self) -> None:
        """Stops the service, and waits until it is gone."""
        self._order("stop")

    def log(self) -> str:
        """The newest lines in the system's log."""
        lstWords = self._words("journalctl", "--no-pager", "-o", "cat", "-n", str(_LINES), "-u")
        return ask(lstWords)[1]


class LinuxGsm(Keeper):
    """A server set up with LinuxGSM. It is known by the path of its script."""

    strTitle = "LinuxGSM"

    def problem(self) -> str:
        """The script has to be there, and refuses to run for the administrator."""
        if WINDOWS:
            return "LinuxGSM is made for Linux."
        if self.strId and not Path(self.strId).is_file():
            return "The LinuxGSM script is not there any more."
        if LINUX and os.geteuid() == 0:
            return "LinuxGSM does not run as root. Start this app as the user the server belongs to."
        return super().problem()

    def find(self, strFolder: str = "") -> list[Found]:
        """The script beside the server's folder, or in the usual places."""
        lstPlaces = (
            [Path(strFolder).parent] if strFolder else [Path.home(), Path("/home/pwserver"), Path.home() / "pwserver"]
        )
        lstFound: list[Found] = []
        for pthPlace in lstPlaces:
            pthScript = pthPlace / "pwserver"
            if pthScript.is_file() and (pthPlace / "lgsm").is_dir():
                lstFound.append(Found(str(pthScript), "pwserver", str(pthPlace)))
        return lstFound

    def phase(self) -> Phase:
        """The server is a normal program, so it is seen without asking."""
        return Phase.UNKNOWN

    def _order(self, strOrder: str, dblLimit: float = 300) -> None:
        """Runs the script with one of its commands."""
        intCode, strOutput = ask([self.strId, strOrder], dblLimit=dblLimit, pthFolder=Path(self.strId).parent)
        if intCode:
            raise WayError(f"LinuxGSM could not {strOrder} the server: {last_line(strOutput)}")

    def start(self) -> None:
        """Starts the server."""
        self._order("start")

    def stop(self) -> None:
        """Stops the server."""
        self._order("stop")

    def update(self) -> bool:
        """LinuxGSM updates the server itself."""
        self._order("update", dblLimit=3600)
        return True

    def log_file(self) -> Path | None:
        """LinuxGSM's own copy of the console."""
        pthLog = Path(self.strId).parent / "log" / "console" / "pwserver-console.log"
        return pthLog if pthLog.is_file() else None


class WindowsService(Keeper):
    """A service of Windows, for example one made with NSSM or WinSW."""

    strTitle = "Windows service"

    def problem(self) -> str:
        """Services like this exist only on Windows."""
        return super().problem() if WINDOWS else "This computer does not use Windows services."

    @staticmethod
    def _words_of(objService: Any) -> str:
        """Everything a service says about the program it starts."""
        strText = str(objService.binpath())
        # NSSM keeps the real program in the registry, and WinSW in a file beside itself.
        import winreg

        strKey = rf"SYSTEM\CurrentControlSet\Services\{objService.name()}\Parameters"
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, strKey) as objKey:  # type: ignore[attr-defined]
                for strName in ("Application", "AppDirectory"):
                    strText += " " + str(winreg.QueryValueEx(objKey, strName)[0])  # type: ignore[attr-defined]
        except OSError:
            pass
        try:
            strText += Path(strText.strip().strip('"')).with_suffix(".xml").read_text(encoding="utf-8", errors="replace")
        except (OSError, ValueError):
            pass
        return strText

    def _services(self) -> Iterator[Any]:
        """All services this user may see."""
        yield from psutil.win_service_iter() if WINDOWS else ()  # type: ignore[attr-defined]

    def find(self, strFolder: str = "") -> list[Found]:
        """The services that start a program from the server's folder."""
        lstFound: list[Found] = []
        for objService in self._services():
            try:
                if _is_about(self._words_of(objService), strFolder):
                    lstFound.append(Found(objService.name(), objService.display_name(), "Windows service"))
            except (psutil.Error, OSError):
                continue
        return lstFound

    def phase(self) -> Phase:
        """What Windows says about it."""
        try:
            strStatus = psutil.win_service_get(self.strId).status()  # type: ignore[attr-defined]
        except psutil.Error as excError:
            raise WayError("This service is not on this computer any more.") from excError
        return {
            "running": Phase.RUNNING,
            "start_pending": Phase.STARTING,
            "stop_pending": Phase.STOPPING,
            "stopped": Phase.STOPPED,
        }.get(strStatus, Phase.UNKNOWN)

    def _order(self, strOrder: str) -> None:
        """Starts or stops it. Windows shows its own question when this user may not."""
        intCode, strOutput = ask([of_windows("sc.exe"), strOrder, self.strId])
        intDenied, intAlready, intNotRunning = 5, 1056, 1062
        if intCode in (0, intAlready, intNotRunning):
            return
        if intCode != intDenied:
            raise WayError(f"Windows could not {strOrder} the service: {last_line(strOutput)}")
        import ctypes

        strWords = subprocess.list2cmdline([strOrder, self.strId])
        if ctypes.windll.shell32.ShellExecuteW(None, "runas", of_windows("sc.exe"), strWords, None, 0) <= 32:  # type: ignore[attr-defined]
            raise WayError("Windows did not get permission for that.")

    def start(self) -> None:
        """Starts the service."""
        self._order("start")

    def stop(self) -> None:
        """Stops the service."""
        self._order("stop")


class OtherContainer(Keeper):
    """A container somebody else made, for example with Docker Compose. It is started and stopped, and never changed."""

    strTitle = "Docker or Podman"

    def __init__(self, strId: str = "", strTool: str = "") -> None:
        """Uses the container with this name."""
        super().__init__(strId)
        strProgram = find_tool(strTool)
        self.objTool = Tool(strProgram) if strProgram else None

    def problem(self) -> str:
        """The tool has to be here and running."""
        if self.objTool is None:
            return "Docker or Podman is not on this computer."
        if self.strId:
            tidy_name(self.strId)
        return super().problem() or self.objTool.problem()

    def _ask(self, *tupWords: str, dblLimit: float = 20) -> str:
        """Asks the tool, and says in words what went wrong."""
        if self.objTool is None:
            raise WayError(self.problem())
        intCode, strOutput = self.objTool.ask(*tupWords, dblLimit=dblLimit)
        if intCode:
            raise WayError(f"The container could not be asked: {last_line(strOutput)}")
        return strOutput

    def find(self, strFolder: str = "") -> list[Found]:
        """Containers that hold a Palworld server, or that share the server's folder."""
        lstFound: list[Found] = []
        if self.objTool is None:
            return lstFound
        for strLine in self._ask("ps", "--all", "--format", "{{.Names}}|{{.Image}}|{{.Status}}").splitlines():
            strName, _, strRest = strLine.partition("|")
            strImage, _, strState = strRest.partition("|")
            if not strRest or strName.startswith("xkiller-palworld-"):
                continue
            blnGame = "palworld" in strImage.lower() or "palworld" in strName.lower()
            if blnGame or (strFolder and self._shares(strName, strFolder)):
                lstFound.append(Found(strName, strName, f"{strImage}, {strState}"))
        return lstFound

    def _shares(self, strName: str, strFolder: str) -> bool:
        """Says if a container was given the server's folder."""
        varMounts = self.objTool.look(strName).get("Mounts") if self.objTool else None
        strWanted = os.path.normcase(strFolder.rstrip("/\\"))
        return any(
            os.path.normcase(str(dicMount.get("Source") or "")) == strWanted
            for dicMount in (varMounts if isinstance(varMounts, list) else [])
            if isinstance(dicMount, dict)
        )

    def folder(self) -> str:
        """The folder on this computer that holds the container's server, or nothing."""
        varMounts = self.objTool.look(self.strId).get("Mounts") if self.objTool else None
        for dicMount in varMounts if isinstance(varMounts, list) else []:
            strSource = str(dicMount.get("Source") or "")
            if strSource and (Path(strSource) / "DefaultPalWorldSettings.ini").is_file():
                return strSource
        return ""

    def rewrites(self) -> bool:
        """Says if the container writes the world settings itself at each start, so that changes made here are lost."""
        varConfig = self.objTool.look(self.strId).get("Config") if self.objTool else None
        lstWords = varConfig.get("Env") if isinstance(varConfig, dict) else None
        dicWords = dict(str(strWord).partition("=")[::2] for strWord in lstWords or [])
        blnKnown = "thijsvanloef" in str(varConfig.get("Image") if isinstance(varConfig, dict) else "")
        return blnKnown and dicWords.get("DISABLE_GENERATE_SETTINGS", "").lower() != "true"

    def phase(self) -> Phase:
        """What the tool says about it."""
        dicLook = self.objTool.look(self.strId) if self.objTool else {}
        if not dicLook:
            raise WayError("This container does not exist any more.")
        if not started(dicLook):
            return Phase.STOPPED
        prcGame = game_inside(dicLook)
        try:
            self.objUsage = Usage(0.0, prcGame.memory_info().rss) if prcGame else None
        except psutil.Error:
            self.objUsage = None
        if self.objUsage is None and self.objTool is not None:
            self.objUsage = self.objTool.measure(self.strId)
        return Phase.RUNNING

    def start(self) -> None:
        """Starts the container."""
        self._ask("start", self.strId, dblLimit=60)

    def stop(self) -> None:
        """Stops the container. It gets the same time to save as every other server."""
        self._ask("stop", "--time", "90", self.strId, dblLimit=120)

    def kill(self) -> None:
        """Ends the container at once."""
        self._ask("kill", self.strId, dblLimit=60)

    def log(self) -> str:
        """The newest lines the container wrote."""
        return self._ask("logs", "--tail", str(_LINES), self.strId)
