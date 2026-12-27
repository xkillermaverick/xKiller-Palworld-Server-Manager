"""Checks Steam for a newer Palworld server and can install it when it is safe to."""

from __future__ import annotations

from ..engine import Busy, Engine
from ..events import Kind, Level
from ..features import BaseRuntime
from ..steamcmd import SteamError
from ..tasks import Cancelled, Task


class ServerUpdates(BaseRuntime):
    """Looks for a new version of the server, and installs it if the user wants that."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without knowing of a new version."""
        super().__init__(objEngine)
        self._dblNextCheck = 0.0
        self._strAnnounced = ""
        self._blnChecking = False
        self._objTask: Task | None = None
        self.strAvailable = ""
        self.dblCheckedAt: float | None = None

    def start(self) -> None:
        """Waits half a minute, so that starting the app stays quick."""
        import time

        self._dblNextCheck = time.time() + 30

    def tick(self, dblNow: float) -> None:
        """Looks when it is time and installs what was found."""
        objEngine = self.objEngine
        if self.strAvailable and objEngine.settings.objServerUpdate.blnInstall and not objEngine.busy:
            self._install()
            return
        if dblNow < self._dblNextCheck or self._blnChecking or objEngine.busy or objEngine.objLayout is None:
            return
        if not objEngine.objLayout.installed:
            return
        self._dblNextCheck = dblNow + objEngine.settings.objServerUpdate.dblCheckHours * 3600
        self._blnChecking = True
        objEngine.background(lambda: self._check(dblNow), "server-update-check")

    def check_now(self) -> None:
        """Looks now instead of later."""
        self._dblNextCheck = 0.0
        self.objEngine.wake()

    def _check(self, dblNow: float) -> None:
        """Compares the installed version with the newest one."""
        objEngine = self.objEngine
        self._objTask = Task("Checking for updates")
        try:
            assert objEngine.objLayout is not None
            strInstalled = objEngine.objLayout.installed_build()
            if not objEngine.lckSteamLock.acquire(timeout=1):
                return
            try:
                strLatest = objEngine.steamcmd.latest_build(self._objTask)
            finally:
                objEngine.lckSteamLock.release()
            self.dblCheckedAt = dblNow
            self.strAvailable = strLatest if strLatest and strInstalled and strLatest != strInstalled else ""
            if self.strAvailable and self._strAnnounced != strLatest:
                self._strAnnounced = strLatest
                objEngine.announce_event(
                    Kind.UPDATE_AVAILABLE, "Palworld update available", f"Build {strLatest}", Level.WARNING
                )
        except (SteamError, Cancelled):
            self._dblNextCheck = dblNow + 900
        finally:
            self._blnChecking = False
            self._objTask = None

    def _install(self) -> None:
        """Installs the new version, with a warning when someone is playing."""
        intOnline = self.objEngine.objSnapshot.objMetrics.intPlayers if self.objEngine.objSnapshot.objMetrics else 0
        intWarn = self.objEngine.settings.objServerUpdate.intWarnMinutes * 60
        try:
            self.objEngine.install_server(intSeconds=intWarn if intOnline else 0)
        except Busy:
            return
        self.strAvailable = ""

    def stop(self) -> None:
        """Stops a check that is still running."""
        if self._objTask is not None:
            self._objTask.cancel()


def create(objEngine: Engine) -> ServerUpdates:
    """Makes this feature for the engine."""
    return ServerUpdates(objEngine)
