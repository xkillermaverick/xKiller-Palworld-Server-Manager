"""Starts, stops and restarts the server."""

from __future__ import annotations

import contextlib
import logging
from datetime import datetime

from ..events import Kind, Level
from ..rest import RestError
from ..tasks import Task
from .states import Busy, State
from .steps import Steps

logApp = logging.getLogger(__name__)

HOLD_SECONDS = 60  # So long do the players get before a paused server closes.


class Running(Steps):
    """Starts, stops and restarts the server."""

    def guard_refused(self) -> bool:
        """Says if PalDefender could not start the last time and took the server down with it."""
        if self.objGuard is None or self.objProcess is None or self.objProcess.running():
            return False
        return self.objGuard.refused(self.objProcess.pthLogFile)

    def start_without_guard(self) -> Task:
        """Lets the server run even when PalDefender cannot, and starts it."""
        self.change_guard_settings({"exitServerOnStartupFailure": "False"})
        return self.start_server()

    def start_server(self, *, blnLook: bool = True) -> Task:
        """Starts the server.

        ``blnLook`` off goes without the look for a new version, for when it has to be back at once.
        """
        self._check_hold()

        def work(objTask: Task) -> None:
            """The job itself."""
            if self.distant:
                self._bring_up_distant(objTask, "Server started")
                return
            if blnLook:
                self._update_before_start(objTask)
            self._bring_up(objTask, "Server started")

        return self._begin("Starting the server", State.STARTING, work)

    def hold(self, strWhy: str, *, blnStart: bool = True) -> Task | None:
        """Pauses the server: it stops, and nothing can start it until this is asked again without a reason.

        It starts again then, unless ``blnStart`` says that it only may.
        """
        strBefore = self.settings.objServer.strHeld
        if strBefore and not strWhy and self._objTask is not None:
            # It may still be closing. Whoever asks tries again, otherwise it would be free but stay off.
            raise Busy(f"Wait for this to finish first: {self._objTask.strName}.")
        self.settings.objServer.strHeld = strWhy
        if strBefore != strWhy:
            self.objStore.save()
            self.announce_event(Kind.PAUSED, "Server paused" if strWhy else "Server resumed", strWhy)
        if strWhy:
            # The players hear that it stops. Why is between the owner and whoever rents it.
            return (
                self.stop_server(HOLD_SECONDS, strReason="Server pausing", blnKeep=True)
                if self.objSnapshot.running
                else None
            )
        return self.start_server() if blnStart and strBefore and self.can_start and not self.objSnapshot.running else None

    @property
    def can_start(self) -> bool:
        """Says if there is a way to start the server from here."""
        return not self.distant or self.objHelper is not None

    def stop_server(self, intSeconds: int = 0, *, strReason: str = "", blnKeep: bool = False) -> Task:
        """Warns the players, saves the world and stops the server. ``blnKeep`` also makes a backup of how it ended."""
        self._forget_plans()

        def work(objTask: Task) -> None:
            """The job itself."""
            if self.distant:
                self._bring_down_distant(objTask, intSeconds, strReason or "Server closing")
            else:
                self._bring_down(objTask, intSeconds, strReason or "Server closing")
                if blnKeep:
                    self._backup_or_warn(objTask, "pause")
            self.announce_event(Kind.STOPPED, "Server stopped", strReason)

        return self._begin("Stopping the server", State.STOPPING, work, blnAlways=True)

    def stop_without_saving(self) -> Task:
        """Ends the server at once. Anything since the last save is lost."""
        self._forget_plans()

        def work(objTask: Task) -> None:
            """The job itself."""
            self._blnExpectExit = True
            objTask.update("Ending the server")
            if self.distant:
                if self.objHelper is not None:
                    self.objHelper.kill()
                else:
                    self.client(dblTimeout=10).stop()
                self.announce_event(Kind.STOPPED, "Server stopped without saving", "", Level.WARNING)
                return
            _, objProcess, objWorld = self._need()
            if not objProcess.blnKept:
                with contextlib.suppress(RestError):
                    self.client(dblTimeout=3).stop()
            if objProcess.blnKept or not objProcess.wait_gone(5):
                objProcess.kill()
            self._after_down(objWorld)
            self.announce_event(Kind.STOPPED, "Server stopped without saving", "", Level.WARNING)

        return self._begin("Ending the server", State.STOPPING, work, blnCanCancel=False, blnAlways=True)

    def restart_server(self, intSeconds: int = 0, *, strReason: str = "", blnBackUp: bool | None = None) -> Task:
        """Stops and starts the server, with a backup in between if the user wants one."""
        self._check_hold()
        if blnBackUp is None:
            blnBackUp = self.objFeatures.is_on("backups") and self.settings.objBackup.blnBeforeRestart

        def work(objTask: Task) -> None:
            """The job itself."""
            self.announce_event(Kind.RESTARTING, "Restart in progress", strReason)
            if self.distant:
                if self.objHelper is None:
                    self._need()
                self._bring_down_distant(objTask, intSeconds, "Server restarting")
                self._bring_up_distant(objTask, "Server restarted")
                return
            self._bring_down(objTask, intSeconds, "Server restarting")
            if blnBackUp:
                self._backup_or_warn(objTask, "restart")
            self._update_before_start(objTask)
            self._bring_up(objTask, "Server restarted")

        return self._begin("Restarting the server", State.STOPPING, work)

    def uptime_started(self) -> datetime | None:
        """The moment the server started."""
        dblStarted = self.objSnapshot.dblStartedAt
        return datetime.fromtimestamp(dblStarted) if dblStarted else None
