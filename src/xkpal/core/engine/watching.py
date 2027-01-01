"""Looks at the server every few seconds, and does what follows from it."""

from __future__ import annotations

import contextlib
import logging
import threading
import time
from dataclasses import replace
from typing import TYPE_CHECKING

from .. import online, power, saves, text
from ..events import Kind, Level
from ..layout import WINDOWS
from ..rest import Metrics, Player, RestError, ServerInfo, WrongPassword
from ..tuning import NORMAL
from .jobs import Jobs
from .states import Busy, Link, Snapshot, State

if TYPE_CHECKING:
    pass

logApp = logging.getLogger(__name__)

MUTE = 300.0  # So many seconds a running server may be silent before it counts as broken.
TRIAL = 180  # Seconds a server has to run with a new add-on before it is trusted.


class Watching(Jobs):
    """Looks at the server every few seconds, and does what follows from it."""

    def start(self, *, blnFirst: bool = True, blnBack: bool = False) -> None:
        """Starts looking after the server in the background.

        It is not the first time when the window and the service take turns, and then a server that is off stays off.
        After a restart of the computer, a server that ran before is brought back.
        """
        if self._thrWorker is None:
            self._blnStartRequested = blnBack or (blnFirst and self.settings.objServer.blnStartWithApp)
            if self.objPaths.linked_players.is_file():
                self.objLinks.watch()
            if blnFirst:
                self._forget_copy()
            self._thrWorker = threading.Thread(target=self._loop, name="engine", daemon=True)
            self._thrWorker.start()

    def close(self) -> None:
        """Stop this app's own work. The Palworld server keeps running."""
        self._objClosing.set()
        self._objWake.set()
        objTask = self._objTask
        if objTask is not None:
            objTask.cancel()
            if self.copied:
                # A second server that nobody sees must not go on without this app.
                objTask.objFinished.wait(20)
                self._forget_copy()
        self.objTransfers.close()
        if "objEditing" in self.__dict__:
            self.objEditing.close()
        if self._thrWorker is not None:
            self._thrWorker.join(timeout=10)
        self.objMetrics.keep()
        self.objOnline.keep()
        self.objFeatures.stop_all()
        self.objDoor.close()

    def watch_players(self, strName: str, blnWanted: bool) -> None:
        """The player list is only requested while something is using it."""
        if blnWanted:
            self._setPlayerWatchers.add(strName)
            self._objWake.set()
        else:
            self._setPlayerWatchers.discard(strName)

    def _loop(self) -> None:
        """The background loop: look at the server, then give every feature its turn."""
        blnFirst = True
        while not self._objClosing.is_set():
            dblBegan = time.monotonic()
            try:
                if blnFirst:
                    # The window has something to show while the website is asked if this install may go on.
                    blnFirst = False
                    self._observe()
                    self.objWebsite.first()
                if self._blnFeaturesDirty:
                    self._blnFeaturesDirty = False
                    self.objFeatures.sync()
                self._observe()
                self._note_online()
                if self._blnStartRequested:
                    self._blnStartRequested = False
                    self._start_with_app()
                self.objFeatures.tick(time.time())
                self.objAllowance.tick(time.time())
                self.objWebsite.tick(time.time())
                self.objGreetings.tick(time.time())
                self.objUsage.tick(time.time())
                self.objLicense.tick()
                self.objReminder.tick(time.time())
                self.objDoor.tick(time.time())
                if "objEditing" in self.__dict__:
                    self.objEditing.close_idle()
            except Exception:
                logApp.exception("The engine loop failed once and will continue")
            dblPause = self._dblPoll if self.objSnapshot.running or self._objTask else max(self._dblPoll, 5.0)
            self._objWake.wait(max(0.2, dblPause - (time.monotonic() - dblBegan)))
            self._objWake.clear()

    def _start_with_app(self) -> None:
        """Starts the server when the app opens, if the user wants that."""
        if self.objSnapshot.enmState is State.STOPPED and not self.objUsage.blocked:
            with contextlib.suppress(Busy):
                self.start_server()

    def _observe_distant(self) -> None:
        """Looks at a server on another computer, which can only be asked over the network."""
        objBefore = self.objSnapshot
        try:
            objClient = self.client()
            objMetrics = objClient.metrics()
            objInfo = objBefore.objInfo or objClient.info()
            tupPlayers = tuple(objClient.players()) if self._setPlayerWatchers else None
        except RestError as excError:
            self._intMisses += 1
            if self._blnWasRunning and (self._intMisses >= 3 or self._blnExpectExit):
                self._blnWasRunning = False
                if not self._blnExpectExit:
                    self.announce_event(Kind.STOPPED, "The server stopped answering", str(excError), Level.WARNING)
            if self._blnWasRunning:
                self._publish(replace(objBefore, enmLink=Link.WAITING, objTask=self._task_view()))
                return
            enmLink = Link.REFUSED if isinstance(excError, WrongPassword) else Link.WAITING
            self._publish(Snapshot(enmState=self._enmTaskState or State.AWAY, enmLink=enmLink, objTask=self._task_view()))
            return
        self._intMisses = 0
        self._blnWasRunning = True
        if self.settings.dicTimedBans:
            self._lift_bans()
        dblStarted = time.time() - objMetrics.intUptime
        if objBefore.dblStartedAt is not None and abs(objBefore.dblStartedAt - dblStarted) < 10:
            dblStarted = objBefore.dblStartedAt
        self.objMetrics.add(0, 0, objMetrics.intPlayers, objMetrics.intFps)
        self._publish(
            Snapshot(
                enmState=self._enmTaskState or State.RUNNING,
                enmLink=Link.READY,
                dblStartedAt=dblStarted,
                objInfo=objInfo,
                objMetrics=objMetrics,
                tupPlayers=tupPlayers,
                objTask=self._task_view(),
            )
        )

    def _observe(self) -> None:
        """Looks at the server on this computer and publishes what it found."""
        if self.distant:
            self._observe_distant()
            return
        objProcess, objLayout = self.objProcess, self.objLayout
        if objProcess is None or objLayout is None or not objLayout.installed:
            self._blnWasRunning = False
            enmState = self._enmTaskState or State.NO_SERVER
            self._publish(Snapshot(enmState=enmState, objTask=self._task_view()))
            return
        objUsage = objProcess.usage()
        if objUsage is None:
            if self._blnWasRunning and not self._blnExpectExit:
                self._blnWasRunning = False
                self._server_vanished(objProcess.exit_code())
            self._blnWasRunning = False
            self._blnReadyReported = False
            self._publish(
                Snapshot(
                    enmState=self._enmTaskState or State.STOPPED,
                    objTask=self._task_view(),
                    intSettingsWaiting=self._count_waiting(),
                    blnAsleep=bool(getattr(self.objFeatures.get("sleep"), "blnAsleep", False)),
                    tupPlans=self._plans(),
                )
            )
            return
        self._blnWasRunning = True
        dblStarted = objProcess.started_at() or time.time()
        self._apply_limits()
        self._keep_fast()
        enmLink, objInfo, objMetrics, tupPlayers = self._ask_server(dblStarted)
        if enmLink is Link.READY:
            self._dblAnswered = time.time()
            if self.settings.dicTimedBans:
                self._lift_bans()
        if (
            enmLink is Link.READY
            and self.objGuard is not None
            and self.objGuard.remembers
            and self.objGuard.awake(dblStarted)
        ):
            self._keep_guard_settings(self.objGuard)
        if self._blnTrial and enmLink is not Link.WAITING and time.time() - dblStarted > TRIAL:
            self._blnTrial = False
            self.objAddons.passed()
        blnReady = enmLink is not Link.WAITING or time.time() - dblStarted > 240
        enmState = self._enmTaskState or (State.RUNNING if blnReady else State.STARTING)
        self.objMetrics.add(
            objUsage.dblCpuPercent,
            objUsage.intMemory,
            objMetrics.intPlayers if objMetrics else 0,
            objMetrics.intFps if objMetrics else 0,
        )
        if objMetrics is not None and self.objTuning is not None:
            if self._tupSpeedSince[0] != dblStarted:
                self._tupSpeedSince = (dblStarted, self.objTuning.now().intTickRate or NORMAL)
            self.objNeeds.note(dblStarted, objMetrics.intPlayers, objUsage.intMemory)
            if objMetrics.intPlayers:
                self.objSpeeds.note(
                    dblStarted, self._tupSpeedSince[1], objMetrics.intFps, objUsage.dblCpuPercent, objMetrics.intPlayers
                )
        tupPlans, dblRestartAt = self._plans(), self._due("scheduled_restart")
        lstRestarts = [dblAt for dblAt, strDo, _strWords in tupPlans if strDo == "restart"]
        self._publish(
            Snapshot(
                enmState=enmState,
                enmLink=enmLink,
                dblStartedAt=dblStarted,
                dblSilentSince=0.0 if enmLink is Link.READY else max(dblStarted, self._dblAnswered),
                dblCpu=objUsage.dblCpuPercent,
                intMemory=objUsage.intMemory,
                objInfo=objInfo,
                objMetrics=objMetrics,
                tupPlayers=tupPlayers,
                objTask=self._task_view(),
                dblRestartAt=min([*lstRestarts, *([dblRestartAt] if dblRestartAt else [])], default=None),
                dblBackupAt=self._due("backups"),
                intSettingsWaiting=self._count_waiting(),
                tupPlans=tupPlans,
            )
        )

    def _note_online(self) -> None:
        """Keeps the time online: whether the server is there, closed on purpose, or gone."""
        objNow, objLog, dblNow = self.objSnapshot, self.objOnline, time.time()
        blnWasUp, strSeen, strWhy = objLog.strNow in (online.UP, online.PLANNED), online.DOWN, ""
        if self.settings.objServer.strHeld:
            strSeen = online.OFF
        elif objNow.enmState is State.RUNNING:
            blnMute = objNow.enmLink is Link.WAITING and 0 < objNow.dblSilentSince < dblNow - MUTE
            strSeen = online.BROKEN if blnMute and objLog.strNow != online.OFF else online.UP
            strWhy = "It ran, but it did not answer."
        elif objNow.enmState in (State.STARTING, State.STOPPING, State.INSTALLING):
            strSeen = online.BUSY
        elif objNow.enmState is State.AWAY and blnWasUp and not self._blnExpectExit:
            strSeen, strWhy = online.BROKEN, "The server stopped answering"
        elif objNow.enmState is State.STOPPED and objLog.strNow == online.PLANNED and self.objEnded.strProblem:
            # It was closed for a job that went wrong, so nobody wanted it to stay closed.
            strSeen, strWhy = online.BROKEN, self.objEnded.strProblem
        objLog.note(dblNow, strSeen, dblStarted=objNow.dblStartedAt or 0.0, strWhy=strWhy)

    def _count_waiting(self) -> int:
        """Counts the changes that wait for the server to stop."""
        if self.objWorld is None or self.objTuning is None or self.objGuard is None:
            return 0
        return len(self.objWorld.pending()) + len(self.objTuning.dicWaiting) + len(self.objGuard.dicWaiting)

    def _apply_limits(self) -> None:
        """Applies the chosen cores and priority again every half minute, because the game can reset them."""
        objLaunch, dblNow = self.settings.objServer.objLaunch, time.monotonic()
        intCores = self.objAllowance.cores(objLaunch.intCores)
        blnWanted = bool(intCores) or objLaunch.strPriority != "normal"
        if self.objProcess is not None and dblNow >= self._dblLimitsAt and (blnWanted or self._blnLimited):
            self._dblLimitsAt = dblNow + 30
            self._blnLimited = blnWanted
            self.objProcess.apply_limits(replace(objLaunch, intCores=intCores))

    def _keep_fast(self) -> None:
        """Tells the system once for each start that the server is not to be slowed down."""
        prcServer = self.objProcess.find() if self.objProcess is not None else None
        if prcServer is not None and prcServer.pid != self._intFastPid:
            self._intFastPid = prcServer.pid
            power.full_speed(prcServer.pid)

    def _due(self, strFeatureId: str) -> float | None:
        """The next moment a feature plans to act."""
        objRuntime = self.objFeatures.get(strFeatureId)
        return objRuntime.dblDueAt if objRuntime is not None else None

    def _plans(self) -> tuple[tuple[float, str, str], ...]:
        """What the timetable does next: when, what and its words."""
        objRuntime = self.objFeatures.get("timetable")
        return objRuntime.tupNext if objRuntime is not None else ()

    def _ask_server(self, dblStarted: float) -> tuple[Link, ServerInfo | None, Metrics | None, tuple[Player, ...] | None]:
        """Asks the running server for its numbers and players."""
        objConnection = self.objWorld.connection() if self.objWorld else None
        if objConnection is None or not objConnection.usable:
            return Link.OFF, None, None, None
        objPrevious = self.objSnapshot
        objKnown = objPrevious.objInfo if objPrevious.dblStartedAt == dblStarted else None
        try:
            objClient = self.client()
            objMetrics = objClient.metrics()
            objInfo = objKnown or objClient.info()
            if self.objLayout is not None:
                self.objVersions.note(self.objLayout, objInfo.strVersion, saves.active_world(self.objLayout))
            tupPlayers = tuple(objClient.players()) if self._setPlayerWatchers else None
        except WrongPassword:
            return Link.REFUSED, objKnown, None, None
        except RestError:
            return Link.WAITING, objKnown, None, None
        return Link.READY, objInfo, objMetrics, tupPlayers

    def _server_vanished(self, intCode: int | None) -> None:
        """The server is gone without being asked: works out if that was a crash and says so."""
        objRuntime = self.objFeatures.get("crash_restart")
        if intCode == 0 and not self.settings.objCrash.blnRestartAfterCleanExit:
            self.announce_event(Kind.STOPPED, "Server stopped", "It was closed from inside the game or its own window.")
            return
        strDetail = "It closed without being asked to."
        if self.objSnapshot.dblStartedAt:
            strDetail += f" It ran for {text.duration(time.time() - self.objSnapshot.dblStartedAt)}."
        if intCode is not None and intCode < 0 and not WINDOWS:
            strDetail += f" Signal {-intCode}."
        elif intCode is not None:
            strDetail += (
                f" Exit code {intCode & 0xFFFFFFFF:#x}." if intCode < 0 or intCode > 255 else f" Exit code {intCode}."
            )
        self.objOnline.note(time.time(), online.BROKEN, strWhy=strDetail)
        if self._undo_addons():
            with contextlib.suppress(Busy):
                self.start_server(blnLook=False)
            return
        if self.guard_refused():
            # Starting again would end the same way, so this waits for a person or for an update.
            self.announce_event(
                Kind.GAVE_UP,
                "PalDefender could not start",
                "It closed the server to keep it protected. Open the PalDefender page to update it or to go on without it.",
                Level.ERROR,
            )
            return
        self.announce_event(Kind.CRASHED, "Server crashed", strDetail, Level.ERROR)
        self._look_into(intCode, self.objSnapshot.dblStartedAt or 0.0)
        if objRuntime is not None:
            objRuntime.server_crashed()

    def _look_into(self, intCode: int | None, dblStarted: float) -> None:
        """Lets the crash detective find out why, when it is on. Its mistakes stay its own."""
        if (objDetective := self.objFeatures.get("crash_detective")) is not None:
            try:
                objDetective.server_crashed(intCode, dblStarted)
            except Exception:
                logApp.exception("The crash could not be looked into")
