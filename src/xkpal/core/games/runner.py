"""Runs one server: starting it, hearing what it says, typing into it, and ending it so that nothing is lost.

What it says goes straight into a file and not through this app. So it goes on when the app is closed, and the app finds
it again at the next start.
"""

from __future__ import annotations

import contextlib
import logging
import os
import subprocess
import time
from collections.abc import Mapping, Sequence
from pathlib import Path

import psutil

from .. import signals
from ..files import read_json, write_json
from ..layout import LINUX, WINDOWS
from ..process import LaunchError, Usage
from . import console, fence
from .catalog import Game

logApp = logging.getLogger(__name__)

_LARGEST_LOG = 64 * 1024**2
_READ_AT_ONCE = 256 * 1024
_FORCED = 10  # Seconds a server gets after the second, stronger word.


class Runner:
    """The program of one server."""

    def __init__(self, objGame: Game, pthRoot: Path, pthOwn: Path) -> None:
        """``pthOwn`` is the folder in which the app keeps the log of this server and what it remembers."""
        self.objGame, self.pthRoot, self._pthOwn = objGame, pthRoot, pthOwn
        self.pthLog, self.pthIn = pthOwn / "server.log", pthOwn / "typed"
        self._prcOwn: subprocess.Popen[bytes] | None = None
        self._prcSeen: psutil.Process | None = None
        self._intRead = 0
        self._lstScreen: list[str] = []
        self._find()

    # Is it there?

    def _find(self) -> None:
        """Finds the server again that this app started before it was closed."""
        varNotes = read_json(self._pthOwn / "running.json")
        with contextlib.suppress(psutil.Error, KeyError, TypeError, ValueError):
            prcThere = psutil.Process(int(varNotes["pid"]))
            # A number is used again. When it started says if it is the same program.
            if abs(prcThere.create_time() - float(varNotes["started"])) < 2:
                self._prcSeen = prcThere
                self._intRead = self._size()

    @property
    def running(self) -> bool:
        """Says if it runs."""
        if self._prcOwn is not None and self._prcOwn.poll() is not None:
            return False
        with contextlib.suppress(psutil.Error):
            return (
                self._prcSeen is not None and self._prcSeen.is_running() and self._prcSeen.status() != psutil.STATUS_ZOMBIE
            )
        return False

    @property
    def process(self) -> psutil.Process | None:
        """The program, while it runs. In the sandbox it is the one behind the fence."""
        if not self.running or self._prcSeen is None:
            return None
        prcIs = self._prcSeen
        with contextlib.suppress(psutil.Error):
            while prcIs.name() == "bwrap":
                lstInside = prcIs.children()
                if not lstInside:
                    break
                prcIs = lstInside[0]
        return prcIs

    @property
    def started_at(self) -> float:
        """When it was started, or 0."""
        with contextlib.suppress(psutil.Error):
            return self._prcSeen.create_time() if self._prcSeen is not None else 0.0
        return 0.0

    @property
    def exit_code(self) -> int | None:
        """With which number it ended, when this app started it."""
        return self._prcOwn.poll() if self._prcOwn is not None else None

    def usage(self) -> Usage | None:
        """How much of the processor and the memory it uses, with everything it started."""
        if not self.running or self._prcSeen is None:
            return None
        dblProcessor, intMemory = 0.0, 0
        with contextlib.suppress(psutil.Error):
            for prcOne in [self._prcSeen, *self._prcSeen.children(recursive=True)]:
                with contextlib.suppress(psutil.Error):
                    dblProcessor += prcOne.cpu_percent()
                    intMemory += prcOne.memory_info().rss
        return Usage(dblProcessor / (psutil.cpu_count() or 1), intMemory)

    def keep_to(self, intCores: int) -> None:
        """Lets it use only so many processor cores, or all of them again with 0. A Mac has no way to do that."""
        intTotal = psutil.cpu_count() or 1
        lstCores = list(range(intTotal))[-intCores:] if 0 < intCores < intTotal else list(range(intTotal))
        prcIs = self.process
        if prcIs is not None and hasattr(prcIs, "cpu_affinity"):
            with contextlib.suppress(psutil.Error, OSError):
                if prcIs.cpu_affinity() != lstCores:
                    prcIs.cpu_affinity(lstCores)

    # Starting

    def start(self, lstWords: Sequence[str], dicMore: Mapping[str, str], blnSandbox: bool = False) -> None:
        """Starts it with these words behind its program."""
        pthProgram = self.pthRoot / self.objGame.program
        if not pthProgram.is_file():
            raise LaunchError(f"There is no server of {self.objGame.strName} in this folder.")
        if self.running:
            raise LaunchError("The server is already running.")
        self._pthOwn.mkdir(parents=True, exist_ok=True)
        with contextlib.suppress(OSError):
            os.replace(self.pthLog, self.pthLog.with_suffix(".before.log"))
        self._intRead, self._lstScreen = 0, []
        pthIn = self.pthRoot / self.objGame.text("in") if self.objGame.text("in") else self.pthRoot
        blnScreen = WINDOWS and self.objGame.flag("screen")
        dicOptions: dict[str, object] = {"cwd": pthIn, "close_fds": True}
        # Behind the fence only the server gets them, and not the program that builds the fence.
        dicOptions["env"] = {**os.environ, **({} if blnSandbox and LINUX else dicMore)}
        if WINDOWS:
            intHow = subprocess.CREATE_NEW_CONSOLE if blnScreen else subprocess.CREATE_NO_WINDOW
            dicOptions["creationflags"] = intHow
            if blnScreen:
                objLook = subprocess.STARTUPINFO()
                objLook.dwFlags |= subprocess.STARTF_USESHOWWINDOW
                objLook.wShowWindow = subprocess.SW_HIDE
                dicOptions["startupinfo"] = objLook
        else:
            dicOptions["start_new_session"] = True
        lstCommand = [str(pthProgram), *lstWords]
        if blnSandbox and LINUX:
            lstCommand = fence.wrap(lstCommand, self.pthRoot, dicMore)
        intIn: int = subprocess.PIPE
        try:
            if not WINDOWS:
                # A pipe with a name. The server holds it open itself, so the app can still type after it was closed.
                self.pthIn.unlink(missing_ok=True)
                os.mkfifo(self.pthIn, 0o600)
                intIn = os.open(self.pthIn, os.O_RDWR)
            with self.pthLog.open("ab") as filLog:
                if not blnScreen:
                    dicOptions |= {"stdin": intIn, "stdout": filLog, "stderr": subprocess.STDOUT}
                with console.heard() if WINDOWS else contextlib.nullcontext():
                    self._prcOwn = subprocess.Popen(lstCommand, **dicOptions)  # type: ignore[call-overload]
            self._prcSeen = psutil.Process(self._prcOwn.pid)
            if blnSandbox and WINDOWS and not fence.hold(self._prcOwn.pid):
                self.end()
                raise LaunchError("Windows did not allow the sandbox.")
            write_json(self._pthOwn / "running.json", {"pid": self._prcOwn.pid, "started": self._prcSeen.create_time()})
        except psutil.Error as excError:
            raise LaunchError("It ended right after its start. Its log says more.") from excError
        except OSError as excError:
            raise LaunchError(f"The server could not be started: {excError.strerror or excError}") from excError
        finally:
            if intIn >= 0:
                os.close(intIn)

    # Hearing and typing

    def _size(self) -> int:
        """How long the log is."""
        with contextlib.suppress(OSError):
            return self.pthLog.stat().st_size
        return 0

    def hear(self) -> list[str]:
        """What it said since the last time, line by line."""
        if WINDOWS and self.objGame.flag("screen") and self.running and self._prcSeen is not None:
            self._copy_screen(self._prcSeen.pid)
        intSize = self._size()
        if intSize < self._intRead:
            self._intRead = 0
        if intSize == self._intRead:
            return []
        intFrom = max(self._intRead, intSize - _READ_AT_ONCE)
        with contextlib.suppress(OSError), self.pthLog.open("rb") as filLog:
            filLog.seek(intFrom)
            bytAll = filLog.read(_READ_AT_ONCE)
            intEnd = bytAll.rfind(b"\n") + 1
            self._intRead = intFrom + intEnd
            lstLines = console.clean(bytAll[:intEnd].decode("utf-8", "replace")).split("\n")
            self._keep_small(intSize)
            return [strLine.rstrip() for strLine in lstLines if strLine.strip()]
        return []

    def _keep_small(self, intSize: int) -> None:
        """Empties a log that got far too long. The server goes on writing at its new end."""
        if intSize > _LARGEST_LOG:
            with contextlib.suppress(OSError):
                os.truncate(self.pthLog, 0)
                self._intRead = 0

    def _copy_screen(self, intPid: int) -> None:
        """What is new on its console goes to the end of the log."""
        lstNow = console.see(intPid)
        if lstNow is None:
            return
        lstNew, self._lstScreen = console.fresh(self._lstScreen, lstNow), lstNow
        if lstNew:
            with contextlib.suppress(OSError), self.pthLog.open("a", encoding="utf-8") as filLog:
                filLog.write("".join(f"{strLine}\n" for strLine in lstNew))

    def last(self, intLines: int = 200) -> list[str]:
        """The end of what it said."""
        with contextlib.suppress(OSError), self.pthLog.open("rb") as filLog:
            filLog.seek(max(0, self._size() - _READ_AT_ONCE))
            strAll = console.clean(filLog.read().decode("utf-8", "replace"))
            return [strLine.rstrip() for strLine in strAll.split("\n") if strLine.strip()][-intLines:]
        return []

    def press(self, strLine: str) -> bool:
        """Types a line into it. False means that it cannot hear this app, because something else started it."""
        if not self.running or self._prcSeen is None:
            return False
        if WINDOWS and self.objGame.flag("screen"):
            return console.press(self._prcSeen.pid, strLine)
        if not WINDOWS:
            with contextlib.suppress(OSError):
                intIn = os.open(self.pthIn, os.O_WRONLY | os.O_NONBLOCK)
                try:
                    return os.write(intIn, f"{strLine}\n".encode()) > 0
                finally:
                    os.close(intIn)
            return False
        # shortcut: on Windows a server only hears what is typed while the app that started it is open. A small program in
        # between could hold the pipe, if people ask for it. Games with a port for commands do not need it.
        if self._prcOwn is None or self._prcOwn.stdin is None:
            return False
        try:
            self._prcOwn.stdin.write(f"{strLine}\n".encode())
            self._prcOwn.stdin.flush()
        except OSError:
            return False
        return True

    # Ending

    def wait_gone(self, dblSeconds: float) -> bool:
        """Waits until it is gone. False means that it still runs."""
        dblEnd = time.monotonic() + dblSeconds
        while self.running:
            if time.monotonic() > dblEnd:
                return False
            time.sleep(0.25)
        return True

    def ask_to_end(self) -> None:
        """What a person at its window would do: Ctrl+C."""
        if (prcIs := self.process) is not None:
            signals.ask_to_close(prcIs.pid, blnBreak=False)

    def end(self, blnAtOnce: bool = False) -> None:
        """Ends it for sure, with everything it started: first with a strong word, then at once."""
        if self._prcSeen is None or not self.running:
            return
        lstAll = [self._prcSeen]
        with contextlib.suppress(psutil.Error):
            lstAll += self._prcSeen.children(recursive=True)
        if not WINDOWS and not blnAtOnce:
            with contextlib.suppress(psutil.Error):
                self._prcSeen.terminate()
            psutil.wait_procs(lstAll, timeout=_FORCED)
        for prcOne in lstAll:
            with contextlib.suppress(psutil.Error):
                prcOne.kill()
        psutil.wait_procs(lstAll, timeout=_FORCED)
        if self._prcOwn is not None:
            with contextlib.suppress(subprocess.TimeoutExpired):
                self._prcOwn.wait(timeout=2)
