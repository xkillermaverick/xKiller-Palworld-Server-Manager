"""What the tests with a real Palworld server share: an engine that prints what happens, and ways to wait."""

import sys
import time
from collections.abc import Callable
from pathlib import Path

from xkpal.core.engine import Engine, Link, State
from xkpal.core.events import Event, Level
from xkpal.core.paths import AppPaths


class RealBench:
    """An engine for a real server, which stops the test as soon as something goes wrong."""

    def __init__(self, pthFolder: Path) -> None:
        """Starts the engine with every optional part off."""
        self.pthFolder = pthFolder.resolve()
        self.lstProblems: list[str] = []
        self.objEngine = Engine(AppPaths(self.pthFolder / "data"), dblPoll=1)
        self.objEngine.objBus.subscribe(self._hear)
        self.objEngine.settings.dicFeatures = dict.fromkeys(self.objEngine.settings.dicFeatures, False)
        self.objEngine.start()

    def _hear(self, varMessage: object) -> None:
        """Prints everything that happens and remembers what went wrong."""
        if isinstance(varMessage, Event):
            print(f"  {varMessage.strLevel}: {varMessage.strTitle}. {varMessage.strDetail}", flush=True)
            if varMessage.strLevel is Level.ERROR:
                self.lstProblems.append(varMessage.strTitle)

    def until(self, strWhat: str, fncCheck: Callable[[], object], dblMinutes: float) -> None:
        """Waits for something, shows the progress, and gives up when it takes too long."""
        print(f"Waiting for: {strWhat}", flush=True)
        dblEnd = time.monotonic() + dblMinutes * 60
        strShown = ""
        while not fncCheck():
            objTask = self.objEngine.objSnapshot.objTask
            strWords = f"{objTask.strName}: {objTask.strDetail}" if objTask else ""
            if strWords != strShown:
                print(f"  {strWords}", flush=True)
                strShown = strWords
            if time.monotonic() > dblEnd or self.lstProblems:
                self.show_log()
                sys.exit(f"Failed while waiting for: {strWhat}. {self.lstProblems}")
            time.sleep(0.5)

    def show_log(self) -> None:
        """Prints the end of the logs."""
        for pthFile in (self.pthFolder / "data").rglob("*.log"):
            print(f"--- {pthFile}")
            print(pthFile.read_text(encoding="utf-8", errors="replace")[-6000:], flush=True)

    def install(self, pthServer: Path) -> None:
        """Downloads the server from Steam."""
        self.objEngine.install_server(pthServer)
        self.until("the download from Steam", self._installed, 40)
        assert self.objEngine.objLayout is not None
        print("Build", self.objEngine.objLayout.installed_build())

    def _installed(self) -> bool:
        """Says if the server is there and nothing is being done."""
        objLayout = self.objEngine.objLayout
        return objLayout is not None and objLayout.installed and not self.objEngine.busy

    def start(self, strWhat: str = "the server to answer") -> None:
        """Starts the server and waits until it answers."""
        self.objEngine.start_server()
        self.until(strWhat, self.ready, 10)

    def ready(self) -> bool:
        """Says if the server answers and nothing is being done."""
        return self.objEngine.objSnapshot.enmLink is Link.READY and not self.objEngine.busy

    def stop(self) -> None:
        """Stops the server and waits until it is closed."""
        self.objEngine.stop_server()
        self.until(
            "the server to close",
            lambda: not self.objEngine.busy and self.objEngine.objSnapshot.enmState is State.STOPPED,
            5,
        )

    def close(self) -> None:
        """Ends everything, also when the test failed halfway."""
        objProcess = self.objEngine.objProcess
        if objProcess is not None and objProcess.running():
            objProcess.kill()
        self.objEngine.close()
