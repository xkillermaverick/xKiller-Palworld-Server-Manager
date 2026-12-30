"""The app without a window. It looks after the server exactly like the window does, and rests while one is open."""

from __future__ import annotations

import logging
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path

import psutil

from ... import APP_NAME, __version__, start
from .. import pieces, power, unpack, ways
from ..engine import Engine, State
from ..events import Event
from ..files import read_json
from ..identity import in_container
from ..layout import LINUX
from ..logs import set_up_logging
from ..paths import AppPaths
from ..process import ServerProcess
from ..settings import AppSettings, LaunchSettings, from_dict
from . import firststart
from .deputy import CLOSE, END, FOLDER, LIMIT, RESTING, START, WORKING, Order, Post
from .turn import Turn

logApp = logging.getLogger(__name__)

# The code that asks the system to start the service again, because there is a newer version of the app now.
AGAIN = 75
# There while the server runs. After a restart of the computer it says that the server has to come back.
RAN = "server-ran.txt"
PROVEN, UNLUCKY = 15.0, 60.0
_STOP_LIMIT, _WINDOW_LIMIT, _FIND_LIMIT = 100.0, 20.0, 10.0
_CALM, _LOOK = 15.0, 3.0


class Runner:
    """Looks after one server until it is told to end."""

    def __init__(self, objPaths: AppPaths, *, blnService: bool = False, blnShow: bool = False) -> None:
        """Knows the settings folder. Nothing runs until run is called."""
        self.objPaths = objPaths
        self.objTurn, self.objPost = Turn(objPaths.pthRoot), Post(objPaths.pthRoot)
        self.objEngine: Engine | None = None
        self._blnService, self._blnShow = blnService, blnShow
        self._evtEnd = threading.Event()
        self._blnFirst, self._blnRested, self._blnShutdown = True, False, False
        self._pthRan = objPaths.pthRoot / FOLDER / RAN
        self._dblSeen = time.monotonic()
        # Servers this program started, so that the system can forget them when they end.
        self._lstStarted: list[ServerProcess] = []
        # Says if the computer is on its way down, for systems that end a service without saying why.
        self.fncShutsDown: Callable[[], bool] = lambda: False
        self._dblLooked = 0.0
        self._objOrdered: ServerProcess | None = None
        self._strOrdered = ""

    def end(self, blnShutdown: bool = False) -> None:
        """Ends it soon. The server goes on, unless the computer itself shuts down."""
        self._blnShutdown = self._blnShutdown or blnShutdown
        self._evtEnd.set()

    def run(self) -> int:
        """Stays here until end is called. Gives the code to end the program with."""
        try:
            while not self._evtEnd.is_set():
                if self._wanted_by_window() or not self.objTurn.take():
                    self._rest()
                    continue
                self.objTurn.end_wish()
                if self._blnService and self._blnRested and newer_ready():
                    logApp.info("There is a newer version of the app, so the service starts again")
                    return AGAIN
                self._work()
            if self._blnRested and self._shuts_down() and self.objTurn.take(_WINDOW_LIMIT):
                # A window was open until now, and it had no time to stop the server.
                self._work()
        finally:
            self.objTurn.give_back()
            self.objPost.gone()
        return 0

    def _shuts_down(self) -> bool:
        """Says if the computer is on its way down."""
        return self._blnShutdown or self.fncShutsDown()

    def _wanted_by_window(self) -> bool:
        """Says if a window waits for its turn. A wish of long ago belongs to a window that is gone."""
        try:
            return time.time() - self.objTurn.wished_at() < UNLUCKY
        except OSError:
            return False

    # A window is open

    def _rest(self) -> None:
        """Waits for the window to close, and does what only the service can do."""
        self._blnRested = True
        self.objPost.keep_saying(RESTING)
        self.objPost.answer(self._do)
        if time.monotonic() - self._dblLooked > _LOOK:
            self._dblLooked = time.monotonic()
            self._forget_ended()
            if (objProcess := self._server()) is not None:
                self._remember(objProcess.running())
        self._evtEnd.wait(0.25)

    def _server(self) -> ServerProcess | None:
        """The server as the settings say it now. It stays the same object as long as they do."""
        objServer = from_dict(AppSettings, read_json(self.objPaths.settings)).objServer
        strFolder = objServer.strFolder.strip()
        if not strFolder or objServer.strAddress.strip():
            return None
        strNow = f"{strFolder} {asdict(objServer.objWay)}"
        if self._objOrdered is None or strNow != self._strOrdered:
            objLayout = ways.layout(Path(strFolder), objServer.objWay)
            self._objOrdered = ways.make(objLayout, objServer.objWay, self.objPaths.pthRoot, self.objPaths.logs)
            self._strOrdered = strNow
        return self._objOrdered

    def _do(self, objOrder: Order) -> str:
        """Does what the window asks. Gives the file with what the server says, when it was started."""
        objProcess = self._server()
        if objProcess is None:
            raise RuntimeError("The service knows no server.")
        objLaunch = from_dict(LaunchSettings, objOrder.dicLaunch)
        # A service has no screen to show a console on.
        objLaunch.blnShowConsole = False
        if objOrder.strWhat == START:
            objProcess.start(objLaunch, blnMapData=objOrder.blnMapData, dicEnvironment=objOrder.dicEnvironment)
            self._lstStarted.append(objProcess)
            return str(objProcess.pthLogFile or "")
        {CLOSE: objProcess.close, END: objProcess.kill, LIMIT: lambda: objProcess.apply_limits(objLaunch)}[
            objOrder.strWhat
        ]()
        return ""

    def _forget_ended(self) -> None:
        """Asks for the code of every server that ended. On Linux and a Mac it stays in the list of programs until then."""
        self._lstStarted = [objProcess for objProcess in self._lstStarted if objProcess.ours]

    # No window is open

    def _work(self) -> None:
        """Looks after the server until a window wants to, or until the end."""
        self._blnRested = False
        self.objPost.say(WORKING)
        self.objEngine = objEngine = Engine(self.objPaths)
        fncLeave = objEngine.objBus.subscribe(_print_event) if self._blnShow else lambda: None
        blnBack = self._blnFirst and self._came_back()
        objEngine.start(blnFirst=self._blnFirst, blnBack=blnBack)
        if self._blnShow and self._blnFirst:
            objEngine.background(lambda: firststart.tell(objEngine, self._evtEnd.is_set), "first-start")
        self._blnFirst = False
        power.full_speed()
        dblBegan, blnProven = time.monotonic(), False
        while not self._evtEnd.wait(0.5):
            self.objPost.keep_saying(WORKING)
            # A job is finished first. A window that does not want to wait takes its wish back.
            if self._wanted_by_window() and not objEngine.busy:
                break
            self._remember(objEngine.objSnapshot.running)
            self._forget_ended()
            if not blnProven and time.monotonic() - dblBegan > PROVEN:
                blnProven = True
                pieces.prove()
                unpack.tidy(self.objPaths.downloads)
        if self._shuts_down():
            self._save_first(objEngine)
        if objEngine.objProcess is not None:
            self._lstStarted.append(objEngine.objProcess)
        objEngine.close()
        fncLeave()
        self.objEngine = None
        self.objPost.say(RESTING)
        self.objTurn.give_back()

    def _save_first(self, objEngine: Engine) -> None:
        """The computer shuts down. Without this the world would lose everything since its last save."""
        if not objEngine.settings.objServer.strFolder.strip():
            return
        # A window was open until a moment ago, so the first look at the server may still have to come.
        dblEnd = time.monotonic() + _FIND_LIMIT
        while objEngine.objSnapshot.enmState == State.NO_SERVER and time.monotonic() < dblEnd:
            time.sleep(0.1)
        objProcess = objEngine.objProcess
        if objEngine.distant or objProcess is None or objProcess.blnKept or not objProcess.running():
            return
        logApp.info("The computer shuts down, so the server is saved and stopped")
        try:
            objTask = objEngine.stop_server(strReason="The computer shuts down")
        except RuntimeError as excError:
            logApp.warning("The server could not be stopped: %s", excError)
            return
        objTask.objFinished.wait(_STOP_LIMIT)

    # After a restart of the computer

    def _remember(self, blnRunning: bool) -> None:
        """Keeps in mind if the server runs. A short break is a restart and changes nothing."""
        if blnRunning:
            self._dblSeen = time.monotonic()
        if blnRunning and not self._pthRan.is_file():
            self._pthRan.parent.mkdir(exist_ok=True)
            self._pthRan.write_text("", encoding="ascii")
        elif not blnRunning and time.monotonic() - self._dblSeen > _CALM:
            self._pthRan.unlink(missing_ok=True)

    def _came_back(self) -> bool:
        """Says if the server ran when the computer was turned off or lost its power."""
        if in_container():
            return self._pthRan.is_file()
        try:
            return self._pthRan.stat().st_mtime < psutil.boot_time()
        except OSError:
            return False


def newer_ready() -> bool:
    """Says if a newer version of the app, or of its packages, will be used from the next start on."""
    tupHere = start.version_in(Path(start.__file__).parents[2])
    return pieces.waiting() or bool(tupHere and ".".join(map(str, tupHere)) != __version__)


def _print_event(varMessage: object) -> None:
    """Shows what happens, for somebody who watches it in a terminal."""
    if isinstance(varMessage, Event):
        strDetail = f": {varMessage.strDetail}" if varMessage.strDetail else ""
        print(f"{time.strftime('%H:%M:%S')}  {varMessage.strTitle}{strDetail}", flush=True)


def _shuts_down() -> bool:
    """Says if Linux is on its way down. A service gets the same signal when only the service is stopped."""
    if not LINUX:
        return False
    try:
        objSaid = subprocess.run(
            ["systemctl", "is-system-running"],  # noqa: S607
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return objSaid.stdout.strip() == "stopping"


def run(strProfile: str = "", *, blnService: bool = False) -> int:
    """Runs without a window: as a service, or in a terminal until Ctrl+C is pressed."""
    objPaths = AppPaths.default(strProfile).ensure()
    set_up_logging(objPaths.logs)
    logApp.info("%s %s without a window%s", APP_NAME, __version__, ", as a service" if blnService else "")
    objRunner = Runner(objPaths, blnService=blnService, blnShow=sys.stdout is not None)
    if blnService and sys.platform == "win32":
        from .onwindows import serve

        return serve(objRunner)
    if not blnService:
        print(f"{APP_NAME} {__version__} looks after your server. Press Ctrl+C to end this.", flush=True)

    def asked(_intSignal: int, _objFrame: object) -> None:
        """The system or the user wants this program to end."""
        objRunner.end()

    for intSignal in {signal.SIGINT, signal.SIGTERM, getattr(signal, "SIGBREAK", signal.SIGTERM)}:
        signal.signal(intSignal, asked)
    if in_container():
        # The game ends with the container, so ending this program is the same as turning a computer off.
        objRunner.fncShutsDown = lambda: True
    elif blnService:
        objRunner.fncShutsDown = _shuts_down
    return objRunner.run()
