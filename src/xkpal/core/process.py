"""Finds, starts and ends the Palworld server process.

``ServerProcess`` runs the server as a plain program. The package ``ways`` builds on it for Wine, containers,
the sandbox and other programs that look after a server. Everything they may change is under "What a way can change".
"""

from __future__ import annotations

import contextlib
import logging
import os
import re
import shlex
import socket
import subprocess
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import IO, TYPE_CHECKING, Protocol

import psutil

from . import administrator
from .layout import CAN_HOST, COPY_FOLDER, WINDOWS, ServerLayout
from .settings import LaunchSettings
from .signals import ask_to_close

if TYPE_CHECKING:
    from .service.deputy import Deputy
    from .steamcmd import SteamCmd
    from .tasks import Task

logApp = logging.getLogger(__name__)

_DRIVE = re.compile(r"^([a-zA-Z]):[\\/]")
# Where Steam asks a server about itself, unless the server is told another port.
_STEAM_PORT = 27015
# A server needs a while until it opens its port. So long, no other server gets the same one.
_PROMISED = 180.0
_dicGiven: dict[int, tuple[int, float]] = {}


class LaunchError(RuntimeError):
    """The server cannot be started or stopped, in words the user can read."""

    pass


@dataclass(frozen=True, slots=True)
class Usage:
    """How much of the computer the server uses."""

    dblCpuPercent: float
    intMemory: int


class Child(Protocol):
    """A program this app started. ``subprocess.Popen`` is one, and the fence on Windows makes its own."""

    @property
    def pid(self) -> int:
        """Its number."""
        ...

    def poll(self) -> int | None:
        """The code it ended with, or None while it runs."""
        ...

    def wait(self, timeout: float | None = None) -> int:
        """Waits until it ended."""
        ...


class Fence(Protocol):
    """Keeps the server away from the rest of the computer. See ``ways.sandbox``."""

    def problem(self) -> str:
        """Why it cannot be used here, or nothing."""
        ...

    def wrap(self, lstCommand: list[str], dicExtra: dict[str, str]) -> tuple[list[str], dict[str, str]]:
        """The command and the extra environment that start the server inside the fence."""
        ...

    def launch(self, lstCommand: list[str], pthFolder: Path, dicExtra: dict[str, str], filOutput: IO[bytes]) -> Child | None:
        """Starts it with the system's own fence. None means that the wrapped command does everything."""
        ...


def split_arguments(strText: str) -> list[str]:
    """Split typed options, keeping quoted values together and backslashes intact."""
    try:
        objLexer = shlex.shlex(strText, posix=True, punctuation_chars=False)
        objLexer.whitespace_split = True
        objLexer.escape = ""
        objLexer.commenters = ""
        return list(objLexer)
    except ValueError as excError:
        raise LaunchError("The extra start options have a quotation mark that is never closed.") from excError


def build_arguments(objLaunch: LaunchSettings, *, blnMapData: bool = False) -> list[str]:
    """Turns the start options into the words the server understands."""
    lstArguments = [f"-port={objLaunch.intPort}"]
    if objLaunch.blnCommunity:
        lstArguments.append("-publiclobby")
        if objLaunch.strPublicIp.strip():
            lstArguments.append(f"-publicip={objLaunch.strPublicIp.strip()}")
        if objLaunch.intPublicPort:
            lstArguments.append(f"-publicport={objLaunch.intPublicPort}")
    if objLaunch.blnPerformanceFlags:
        lstArguments += ["-useperfthreads", "-NoAsyncLoadingThread", "-UseMultithreadForDS"]
        if objLaunch.intWorkerThreads:
            lstArguments.append(f"-NumberOfWorkerThreadsServer={objLaunch.intWorkerThreads}")
    if objLaunch.blnJsonLog:
        lstArguments.append("-logformat=json")
    if blnMapData:
        lstArguments.append("-enable-gamedata-api")
    return lstArguments + split_arguments(objLaunch.strExtra)


def _is_free(intPort: int) -> bool:
    """Says if no program on this computer uses a UDP port."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sckProbe:
        try:
            sckProbe.bind(("", intPort))
        except OSError:
            return False
        return True


def steam_port(objLaunch: LaunchSettings) -> list[str]:
    """Another port for Steam, when a second server on this computer already has the usual one.

    Without it, both want the same port, and on Linux the second one waits two minutes before it goes on.
    """
    if any(strWord.lower().startswith("-queryport") for strWord in split_arguments(objLaunch.strExtra)):
        return []
    dblNow = time.monotonic()
    for intPort in range(_STEAM_PORT, _STEAM_PORT + 100):
        intOwner, dblGivenAt = _dicGiven.get(intPort, (objLaunch.intPort, 0.0))
        blnPromised = intOwner != objLaunch.intPort and dblNow - dblGivenAt < _PROMISED
        if not blnPromised and _is_free(intPort):
            _dicGiven[intPort] = (objLaunch.intPort, dblNow)
            return [] if intPort == _STEAM_PORT else [f"-queryport={intPort}"]
    return []


class ServerProcess:
    """Tracks one server folder. Servers from other folders are never touched."""

    # Another program starts the server and would bring it back, so that program has to be asked to stop it.
    blnKept = False
    # How long a start may take until the server's program is there.
    dblPatience = 5.0

    def __init__(self, objLayout: ServerLayout, pthLogFolder: Path) -> None:
        """Looks after the server program in one folder."""
        self.objLayout = objLayout
        self._pthLogs = pthLogFolder
        self._prcServer: psutil.Process | None = None
        self._prcChild: Child | None = None
        self.objFence: Fence | None = None
        # The service, when it runs. A server it starts goes on after the window is closed and the user signed out.
        self.objDeputy: Deputy | None = None
        # Ports only this computer needs, like the control connection. A container has to be told about them.
        self.tupInnerPorts: tuple[int, ...] = ()
        self.pthLogFile: Path | None = self._newest_log()

    def _newest_log(self) -> Path | None:
        """The log of the last start."""
        lstLogs = sorted(self._pthLogs.glob("server-*.log"))
        return lstLogs[-1] if lstLogs else None

    def find(self) -> psutil.Process | None:
        """The running server, or None. Cheap when it is already known."""
        # Several parts of the app ask at the same time, and each may take the server off or put it back meanwhile.
        prcKnown = self._prcServer
        if prcKnown is not None:
            try:
                if prcKnown.is_running() and prcKnown.status() != psutil.STATUS_ZOMBIE:
                    return prcKnown
            except psutil.Error:
                pass
            self._prcServer = None
        strRoot = os.path.normcase(str(_resolve(self.objLayout.pthRoot)))
        strCopy = f"{strRoot}{os.sep}{os.path.normcase(COPY_FOLDER)}{os.sep}"
        lstFound: list[psutil.Process] = []
        for prcServer in psutil.process_iter(["name"]):
            with contextlib.suppress(psutil.Error, OSError, IndexError):
                if not self._name_of(prcServer).lower().startswith("palserver-"):
                    continue
                strProgram = self._program_of(prcServer)
                # The copy of a test run is in the same folder, but it is another server.
                if strProgram.startswith(strCopy):
                    continue
                if strProgram.startswith(strRoot + os.sep) and prcServer.status() != psutil.STATUS_ZOMBIE:
                    lstFound.append(prcServer)
        # The console build can start the real server as a child, so prefer the largest.
        prcFound = max(lstFound, key=_memory) if lstFound else None
        self._prcServer = prcFound
        return prcFound

    # What a way can change

    def running(self) -> bool:
        """Says if the server runs. A server in a container can run without a process that is visible here."""
        return self.find() is not None

    def problem(self) -> str:
        """Why the server cannot run this way on this computer, or nothing."""
        return "" if CAN_HOST else "Palworld's server runs on Windows and Linux only."

    def get_ready(self, objTask: Task) -> None:
        """Sets up what is needed before the first start."""

    def install(self, objSteam: SteamCmd, objTask: Task, fncLine: Callable[[str], None]) -> None:
        """Installs, updates or repairs the server's files."""
        objSteam.install(self.objLayout, objTask, fncLine)

    def close(self) -> None:
        """Asks the server to close the way Ctrl+C does, when its control connection does not answer."""
        prcServer = self.find()
        if prcServer is None:
            return
        if self._deputized:
            self._ask_deputy(lambda objDeputy: objDeputy.close())
        else:
            ask_to_close(prcServer.pid)

    @property
    def ours(self) -> bool:
        """Says if this app started the server that runs now."""
        return self._prcChild is not None and self._prcChild.poll() is None

    @property
    def _deputized(self) -> bool:
        """Says if the service has to do it: it rests now, and this app did not start the server itself."""
        return self.objDeputy is not None and not self.ours and self.objDeputy.ready

    def _ask_deputy[T](self, fncAsk: Callable[[Deputy], T]) -> T:
        """Lets the service do something, and gives its refusal in the usual form."""
        assert self.objDeputy is not None
        try:
            return fncAsk(self.objDeputy)
        except (RuntimeError, OSError) as excError:
            raise LaunchError(str(excError)) from excError

    def freshen_log(self) -> None:
        """Fetches the newest lines, when the server's words do not reach the log file by themselves."""

    def _arrange(self, lstCommand: list[str], dicExtra: dict[str, str]) -> tuple[list[str], dict[str, str]]:
        """The command and the extra environment that really start the server."""
        return lstCommand, dicExtra

    def _name_of(self, prcServer: psutil.Process) -> str:
        """The name of the program a process runs. Quick, because every process is asked."""
        if self.objLayout.blnWindows and not WINDOWS:
            # In Wine the server names its process after its first thread, so only the command line still tells.
            return prcServer.cmdline()[0].replace("\\", "/").rpartition("/")[2]
        return prcServer.info["name"] or ""

    def _program_of(self, prcServer: psutil.Process) -> str:
        """Where the program of a process is, in the form that paths are compared in."""
        if self.objLayout.blnWindows and not WINDOWS:
            # Wine shows itself as the program, so the server is known by what it was started with.
            strProgram = prcServer.cmdline()[0]
            if mchDrive := _DRIVE.match(strProgram):
                strProgram = str(self._drive(mchDrive[1].lower()) / strProgram[mchDrive.end() :].replace("\\", "/"))
            return os.path.normcase(os.path.realpath(strProgram))
        try:
            strProgram = prcServer.exe()
        except psutil.AccessDenied:
            strProgram = ""
        # The program of another user cannot be looked up, but what it was started with can.
        return os.path.normcase(str(_resolve(Path(strProgram or prcServer.cmdline()[0]))))

    def _drive(self, _strLetter: str) -> Path:
        """Where a drive of Wine is on this computer. Drive Z is the whole disk in every Wine."""
        return Path("/")

    # The same for every way

    def usage(self) -> Usage | None:
        """Measures the processor and memory use, or None when it does not run."""
        prcServer = self.find()
        if prcServer is None:
            return None
        try:
            with prcServer.oneshot():
                dblCpu = prcServer.cpu_percent(None) / (psutil.cpu_count() or 1)
                return Usage(round(dblCpu, 1), prcServer.memory_info().rss)
        except psutil.Error:
            return None

    def started_at(self) -> float | None:
        """The moment the server program started."""
        prcServer = self.find()
        try:
            return prcServer.create_time() if prcServer else None
        except psutil.Error:
            return None

    def exit_code(self) -> int | None:
        """How the last server ended, when this app started it."""
        return self._prcChild.poll() if self._prcChild else None

    def command(self, objLaunch: LaunchSettings, *, blnMapData: bool = False) -> list[str]:
        """The full command that starts the server."""
        lstWords = build_arguments(objLaunch, blnMapData=blnMapData)
        return [str(self.objLayout.console_binary), "Pal", *lstWords, *steam_port(objLaunch)]

    def apply_limits(self, objLaunch: LaunchSettings) -> None:
        """The game picks its own cores a little after starting, so this is repeated now and then."""
        prcServer = self.find()
        if prcServer is None:
            return
        if self._deputized:
            with contextlib.suppress(LaunchError):
                self._ask_deputy(lambda objDeputy: objDeputy.limit(objLaunch))
            return
        with contextlib.suppress(psutil.Error, OSError, ValueError, AttributeError):
            if WINDOWS:
                intLevel = {"above": psutil.ABOVE_NORMAL_PRIORITY_CLASS, "high": psutil.HIGH_PRIORITY_CLASS}.get(
                    objLaunch.strPriority, psutil.NORMAL_PRIORITY_CLASS
                )
                if prcServer.nice() != intLevel:
                    prcServer.nice(intLevel)
            intTotal = psutil.cpu_count() or 1
            # The last cores are used, because Windows does most of its own work on the first ones.
            lstWanted = (
                list(range(max(0, intTotal - objLaunch.intCores), intTotal))
                if 0 < objLaunch.intCores < intTotal
                else list(range(intTotal))
            )
            if prcServer.cpu_affinity() != lstWanted:
                prcServer.cpu_affinity(lstWanted)

    def start(
        self, objLaunch: LaunchSettings, *, blnMapData: bool = False, dicEnvironment: Mapping[str, str] | None = None
    ) -> None:
        """Starts the server program and writes what it says to a log."""
        if not self.objLayout.installed:
            raise LaunchError(f"There is no Palworld server in {self.objLayout.pthRoot}.")
        if self.running():
            raise LaunchError("The server is already running.")
        if self.objDeputy is not None and self.objDeputy.ready:
            self._prcChild = None
            self.pthLogFile = self._ask_deputy(lambda objDeputy: objDeputy.start(objLaunch, blnMapData, dicEnvironment))
            return
        lstCommand, dicExtra = self._arrange(self.command(objLaunch, blnMapData=blnMapData), dict(dicEnvironment or {}))
        if self.objFence is not None:
            lstCommand, dicExtra = self.objFence.wrap(lstCommand, dicExtra)
        dicOptions: dict[str, object] = {"cwd": self.objLayout.pthRoot, "stdin": subprocess.DEVNULL, "close_fds": True}
        if dicExtra:
            dicOptions["env"] = {**os.environ, **dicExtra}
        if WINDOWS:
            intGroup = subprocess.CREATE_NEW_PROCESS_GROUP
            intWindow = subprocess.CREATE_NEW_CONSOLE if objLaunch.blnShowConsole else subprocess.CREATE_NO_WINDOW
            dicOptions["creationflags"] = intGroup | intWindow
        else:
            dicOptions["start_new_session"] = True
        try:
            if objLaunch.blnShowConsole and WINDOWS and self.objFence is None and not self.blnKept:
                self.pthLogFile = None
                dicOptions.pop("stdin")
                self._prcChild = self._without_rights(lstCommand, dicExtra, None)
                if self._prcChild is None:
                    self._prcChild = subprocess.Popen(lstCommand, **dicOptions)  # type: ignore[call-overload]
            else:
                # Output goes to a file, not a pipe, so the server survives this app closing.
                self._trim_logs()
                self._pthLogs.mkdir(parents=True, exist_ok=True)
                self.pthLogFile = self._pthLogs / f"server-{datetime.now():%Y%m%d-%H%M%S}.log"
                with self.pthLogFile.open("ab") as filOutput:
                    if self.objFence is not None:
                        self._prcChild = self.objFence.launch(lstCommand, self.objLayout.pthRoot, dicExtra, filOutput)
                    else:
                        self._prcChild = self._without_rights(lstCommand, dicExtra, filOutput)
                    if self._prcChild is None:
                        self._prcChild = subprocess.Popen(  # type: ignore[call-overload]
                            lstCommand, stdout=filOutput, stderr=subprocess.STDOUT, **dicOptions
                        )
        except PermissionError as excError:
            raise LaunchError(
                "This computer may not run the server's program. Server setup, Files and permissions shows why and fixes it."
            ) from excError
        except OSError as excError:
            raise LaunchError(f"The server could not be started: {excError.strerror or excError}") from excError

    def _without_rights(self, lstCommand: list[str], dicExtra: dict[str, str], filOutput: IO[bytes] | None) -> Child | None:
        """Starts the server as a normal program when this app is an administrator. Gives None when there is no need."""
        if not WINDOWS or self.blnKept or not administrator.all_rights():
            return None
        from .ways.lowrights import NormalRights

        try:
            return NormalRights(self.objLayout.pthRoot).launch(lstCommand, self.objLayout.pthRoot, dicExtra, filOutput)
        except (RuntimeError, OSError) as excError:
            # Better a server with too many rights, as in every other tool, than none.
            logApp.warning("The server keeps the administrator rights of this app: %s", excError)
            return None

    def run_beside(self, pthProgram: Path) -> None:
        """Open another program and wait until it is closed."""
        try:
            subprocess.run([str(pthProgram)], cwd=pthProgram.parent, stdin=subprocess.DEVNULL, check=False)
        except OSError as excError:
            raise LaunchError(f"{pthProgram.stem} could not be opened: {excError.strerror or excError}") from excError

    def _trim_logs(self, intKeep: int = 10) -> None:
        """Keeps only the last logs."""
        for pthOld in sorted(self._pthLogs.glob("server-*.log"))[: -(intKeep - 1)]:
            with contextlib.suppress(OSError):
                pthOld.unlink()

    def wait_gone(self, dblTimeout: float) -> bool:
        """Waits until the server is gone. Says False when it still runs."""
        dblDeadline = time.monotonic() + dblTimeout
        while time.monotonic() < dblDeadline:
            if not self.running():
                self._reap()
                return True
            time.sleep(0.25)
        return not self.running()

    def _reap(self) -> None:
        """Collects the ended program, so that it does not stay in the process list."""
        if self._prcChild is not None:
            with contextlib.suppress(subprocess.TimeoutExpired):
                self._prcChild.wait(timeout=5)

    def kill(self) -> None:
        """End the server and anything it started, at once."""
        prcServer = self.find()
        if prcServer is None:
            return
        if self._deputized:
            self._ask_deputy(lambda objDeputy: objDeputy.end())
            self._prcServer = None
            return
        lstFamily: Sequence[psutil.Process] = [prcServer]
        with contextlib.suppress(psutil.Error):
            lstFamily = [*prcServer.children(recursive=True), prcServer]
        for prcMember in lstFamily:
            with contextlib.suppress(psutil.Error):
                prcMember.kill()
        lstLeft = psutil.wait_procs(list(lstFamily), timeout=15)[1]
        self._prcServer = None
        self._reap()
        if prcServer in lstLeft:
            raise LaunchError("The server could not be ended, because it belongs to another user of this computer.")


def _resolve(pthLocation: Path) -> Path:
    """The full path, or the path as it is when that cannot be worked out."""
    try:
        return pthLocation.resolve()
    except OSError:
        return pthLocation


def _memory(prcServer: psutil.Process) -> int:
    """The memory a program uses."""
    try:
        return int(prcServer.memory_info().rss)
    except psutil.Error:
        return 0
