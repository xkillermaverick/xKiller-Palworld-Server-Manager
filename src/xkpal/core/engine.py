"""Runs the server and everything around it. Knows nothing about the window."""

from __future__ import annotations

import contextlib
import functools
import logging
import re
import shlex
import socket
import tempfile
import threading
import time
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import datetime
from enum import StrEnum
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from . import addons, backup, doctor, duties, mods, ownwork, power, rcon, saves, text, versionlist, versions, ways, whom
from .addons import PALDEFENDER, SAVE_TOOLS, Addon, Addons
from .backup import Backup, BackupError
from .catalog import BY_KEY, SECRET_KEYS
from .door import Door
from .download import DownloadError, download
from .events import Event, EventBus, History, Kind, Level
from .features import FeatureHost
from .guard import Guard, GuardClient, GuardError
from .heldback import HeldFiles
from .ini import IniError
from .layout import MAC, WINDOWS, ServerLayout, carry_settings
from .metrics import MetricHistory
from .modstore.archive import ENDINGS
from .modstore.goods import ModFile
from .modstore.keeper import Keeper, Kept, Origin
from .modstore.shown import Shown, gather
from .needs import NeedLog
from .paths import AppPaths
from .process import LaunchError, ServerProcess
from .programs import open_console
from .rcon import RconError
from .rest import MESSAGE_LIMIT, Metrics, Player, RestClient, RestError, ServerInfo, WrongPassword
from .rightsfix import FileCare, RightsError
from .schedule import warning_marks
from .secrets import SecretStore
from .settings import SettingsStore, WaySettings
from .steamcmd import SteamCmd, SteamError, check_space
from .tasks import Cancelled, Task
from .themefile import ThemeError
from .transfers import Transfers
from .tuning import NORMAL, EngineConfig, SpeedLog
from .usage import Usage
from .versions import VersionError, VersionLog
from .website import Website
from .worldconfig import WorldConfig
from .worlds.savefile import SaveError

if TYPE_CHECKING:
    from .service.deputy import Deputy
    from .worlds.links import Links
    from .worlds.tools import WorldTools

logApp = logging.getLogger(__name__)

TRIAL = 180  # Seconds a server has to run with a new add-on before it is trusted.
PROBLEMS = (
    LaunchError,
    RestError,
    RconError,
    SteamError,
    ThemeError,
    VersionError,
    BackupError,
    DownloadError,
    IniError,
    RightsError,
    SaveError,
    OSError,
    ValueError,
)


class State(StrEnum):
    """What the server is doing right now."""

    NO_SERVER = "no_server"
    STOPPED = "stopped"
    STARTING = "starting"
    RUNNING = "running"
    STOPPING = "stopping"
    INSTALLING = "installing"
    AWAY = "away"


class Link(StrEnum):
    """How well the app can talk to the running server."""

    OFF = "off"
    WAITING = "waiting"
    READY = "ready"
    REFUSED = "refused"


class Busy(RuntimeError):
    """Another job is still running."""


@dataclass(frozen=True, slots=True)
class TaskView:
    """The running job, in the form the window shows."""

    strName: str
    strDetail: str
    dblPercent: float | None
    blnCanCancel: bool


@dataclass(frozen=True, slots=True)
class Ended:
    """The last job that ended, and what went wrong with it."""

    intNumber: int = 0
    strName: str = ""
    strProblem: str = ""


@dataclass(frozen=True, slots=True)
class Snapshot:
    """Everything known about the server at one moment. A new one is made every few seconds."""

    enmState: State = State.NO_SERVER
    enmLink: Link = Link.OFF
    dblStartedAt: float | None = None
    dblSilentSince: float = 0.0  # Since when a running server has not answered. 0 while it does.
    dblCpu: float = 0.0
    intMemory: int = 0
    objInfo: ServerInfo | None = None
    objMetrics: Metrics | None = None
    tupPlayers: tuple[Player, ...] | None = None
    objTask: TaskView | None = None
    dblRestartAt: float | None = None
    dblBackupAt: float | None = None
    intSettingsWaiting: int = 0
    blnAsleep: bool = False

    @property
    def running(self) -> bool:
        """Says if the server is running."""
        return self.dblStartedAt is not None


@dataclass(frozen=True, slots=True)
class SettingsChanged:
    """Sent after any choice in the app is saved."""


@dataclass(frozen=True, slots=True)
class LogLine:
    """One line for the console page."""

    strText: str


class Engine:
    """The heart of the app: looks after one server and runs one job at a time."""

    def __init__(self, objPaths: AppPaths, *, dblPoll: float = 3.0) -> None:
        """Opens the settings and records of one profile. Nothing runs until start is called."""
        self.objPaths = objPaths.ensure()
        self.objStore = SettingsStore(objPaths.settings)
        self.objSecrets = SecretStore(objPaths.secrets)
        self.objBus = EventBus()
        self.objHistory = History(objPaths.history)
        self.objMetrics = MetricHistory()
        self.objFeatures = FeatureHost(self)
        self.objWebsite = Website(self)
        self.objUsage = Usage(self)
        self.objDoor = Door(self)
        self.objSnapshot = Snapshot()
        self.lckSteamLock = threading.Lock()
        self.objAddons = Addons(objPaths.pthRoot / "addons.json", objPaths.tools)
        self._blnTrial = True  # An add-on is new since the server last ran well, as far as is known.
        self._dblLimitsAt = 0.0
        self._blnLimited = False
        self._intFastPid = 0
        self._dblPoll = dblPoll
        self._objWake = threading.Event()
        self._objClosing = threading.Event()
        self._lckGuard = threading.RLock()
        self._objTask: Task | None = None
        self.objEnded = Ended()
        self._enmTaskState: State | None = None
        self._blnExpectExit = False
        self._blnReadyReported = False
        self._blnWasRunning = False
        self._setPlayerWatchers: set[str] = set()
        self._thrWorker: threading.Thread | None = None
        self._blnFeaturesDirty = True
        self._blnStartRequested = False
        self._intMisses = 0
        # Set by a window. It asks the service, when there is one, to start and end the server.
        self.objDeputy: Deputy | None = None
        self.objSpeeds = SpeedLog(objPaths.pthRoot / "speeds.json")
        self.objNeeds = NeedLog(objPaths.pthRoot / "needs.json")
        self.objVersions = VersionLog(objPaths.pthRoot / "versions.json")
        self._dblAnswered = 0.0
        self._tupSpeedSince: tuple[float, int] = (0.0, NORMAL)
        self._bind_server()
        self.objFiles = FileCare(self)
        self.objTransfers = Transfers(self)
        self.objHeld = HeldFiles(objPaths.pthRoot / "held back")
        # Looks at a file the user picked, and raises DownloadError to refuse it. The virus scanner sets this.
        self.fncCheckOwn: Callable[[Path], None] | None = None
        self.objTransfers.dicThen["mod"] = self._mod_arrived
        self.objMods = Keeper(objPaths.pthRoot / "mods.json")

    # Setup

    @property
    def settings(self):
        """The user's settings."""
        return self.objStore.objValue

    @functools.cached_property
    def objWorlds(self) -> WorldTools:
        """The world tools. They are only loaded when somebody uses them."""
        from .worlds.tools import WorldTools

        return WorldTools(self)

    @functools.cached_property
    def objLinks(self) -> Links:
        """Players with more than one account. Also only loaded when there are some."""
        from .worlds.links import Links

        return Links(self)

    def _bind_server(self) -> None:
        """Points the app at the chosen server folder, or at nothing."""
        strFolder, objWay = self.settings.objServer.strFolder.strip(), self.settings.objServer.objWay
        # The panel that starts and stops a server on another computer. The control connection alone can only stop it.
        self.objHelper: ways.Keeper | None = None
        if self.distant and objWay.strWay == "kept" and objWay.strKeeper in ("amp", "panel"):
            self.objHelper = ways.keeper(objWay, self.objSecrets.get("keeper_password"))
        if strFolder and not self.distant:
            self.objLayout: ServerLayout | None = ways.layout(Path(strFolder), objWay)
            self.objProcess: ServerProcess | None = ways.make(
                self.objLayout,
                objWay,
                self.objPaths.pthRoot,
                self.objPaths.logs,
                self.objSecrets.get("keeper_password") if objWay.strWay == "kept" else "",
            )
            self.objProcess.objDeputy = self.objDeputy
            self.objWorld: WorldConfig | None = WorldConfig(self.objLayout, self.objPaths.pthRoot / "waiting-settings.json")
            self.objTuning: EngineConfig | None = EngineConfig(self.objLayout, self.objPaths.pthRoot / "waiting-engine.json")
            self.objGuard: Guard | None = Guard(self.objLayout, self.objPaths.pthRoot / "waiting-paldefender.json")
            # The power can go while the version changes.
            with contextlib.suppress(OSError):
                if versions.put_right(self.objLayout):
                    logApp.warning("A change of the Palworld version was not finished, so it was undone")
        else:
            self.objLayout = self.objProcess = self.objWorld = self.objTuning = self.objGuard = None

    def use_deputy(self, objDeputy: Deputy) -> None:
        """Lets the service start and end the server while it rests."""
        self.objDeputy = objDeputy
        if self.objProcess is not None:
            self.objProcess.objDeputy = objDeputy

    @property
    def unattended(self) -> bool:
        """Says if a service goes on with the work when this window closes."""
        return self.objDeputy is not None and self.objDeputy.ready

    @property
    def distant(self) -> bool:
        """The server runs on another computer, so only its control connection can be used."""
        return bool(self.settings.objServer.strAddress.strip())

    @property
    def steamcmd(self) -> SteamCmd:
        """Valve's download tool, from the folder the user chose or our own."""
        strFolder = self.settings.objServer.strSteamcmdFolder.strip()
        return ways.steamcmd(
            Path(strFolder) if strFolder else self.objPaths.default_steamcmd, self.settings.objServer.objWay
        )

    @property
    def backup_folder(self) -> Path:
        """The folder that holds the backups."""
        strFolder = self.settings.objBackup.strFolder.strip()
        return Path(strFolder) if strFolder else self.objPaths.default_backups

    def use_server(self, pthFolder: Path) -> None:
        """Switches to another server folder on this computer."""
        with self._lckGuard:
            if self._objTask is not None:
                raise Busy(f"Wait for this to finish first: {self._objTask.strName}.")
            self.settings.objServer.strFolder = str(pthFolder)
            self.settings.objServer.strAddress = ""
            # A folder can hold a server that this computer only runs with Wine or in a container.
            if strFitting := ways.guess(pthFolder, self.settings.objServer.objWay):
                self.settings.objServer.objWay.strWay = strFitting
            self._bind_server()
            self._blnWasRunning = False
        self.save_settings()

    def use_way(self, objWay: WaySettings, strPassword: str | None = None) -> None:
        """Changes how the server runs. Its folder, worlds and settings stay where they are."""
        with self._lckGuard:
            if self._objTask is not None:
                raise Busy(f"Wait for this to finish first: {self._objTask.strName}.")
            objLayout, objProcess = self.objLayout, self.objProcess
            if objProcess is not None and objProcess.running() and (objProcess.ours or objWay.strWay != "kept"):
                raise LaunchError("Stop the server first. Another way of running it can only take over while it is off.")
            if strPassword is not None:
                self.objSecrets.set("keeper_password", strPassword)
            if self.settings.objServer.objWay.blnSandbox and not objWay.blnSandbox and self.objLayout is not None:
                ways.leave_sandbox(self.objLayout.pthRoot)
            self.settings.objServer.objWay = objWay
            self._bind_server()
            if objLayout is not None and self.objLayout is not None and objLayout.blnWindows != self.objLayout.blnWindows:
                carry_settings(objLayout, self.objLayout)
                self._bind_server()
            self._blnWasRunning = False
        self.save_settings()

    def use_distant(self, strAddress: str, intPort: int, strPassword: str) -> ServerInfo:
        """Look after a server on another computer. Nothing is kept unless it answers."""
        strAddress = strAddress.strip()
        if not re.fullmatch(r"[A-Za-z0-9._:-]{1,253}", strAddress):
            raise ValueError("Type only the other computer's address, for example 192.168.1.20.")
        objInfo = RestClient(intPort, strPassword, strHost=strAddress).info()
        with self._lckGuard:
            if self._objTask is not None:
                raise Busy(f"Wait for this to finish first: {self._objTask.strName}.")
            self.objSecrets.set("server_password", strPassword)
            self.settings.objServer.strAddress = strAddress
            self.settings.objServer.intControlPort = intPort
            self._bind_server()
            self._blnWasRunning = False
        self.save_settings()
        return objInfo

    def leave_distant(self) -> None:
        """Stops looking after a server on another computer and forgets its password."""
        with self._lckGuard:
            if self._objTask is not None:
                raise Busy(f"Wait for this to finish first: {self._objTask.strName}.")
            self.settings.objServer.strAddress = ""
            self._bind_server()
            self._blnWasRunning = False
        self.objSecrets.set("server_password", "")
        self.save_settings()

    def save_settings(self) -> None:
        """Saves the settings and lets every part know they changed."""
        lstChanges = self.objStore.changes()
        self.objStore.save()
        for strTitle, strDetail in lstChanges:
            self.announce_event(Kind.SETTING, strTitle, strDetail)
        self.objWebsite.apply()
        self._blnFeaturesDirty = True
        self._objWake.set()
        self.objBus.publish(SettingsChanged())

    def client(self, dblTimeout: float = 5.0) -> RestClient:
        """Makes a connection to the server's REST API."""
        if self.distant:
            objServer = self.settings.objServer
            return RestClient(
                objServer.intControlPort,
                self.objSecrets.get("server_password"),
                strHost=objServer.strAddress.strip(),
                dblTimeout=dblTimeout,
            )
        objConnection = self.objWorld.connection() if self.objWorld else None
        if objConnection is None or not objConnection.usable:
            raise RestError("The connection to the server is turned off.")
        return RestClient(objConnection.intPort, objConnection.strPassword, dblTimeout=dblTimeout)

    # Lifetime

    def start(self, *, blnFirst: bool = True, blnBack: bool = False) -> None:
        """Starts looking after the server in the background.

        It is not the first time when the window and the service take turns, and then a server that is off stays off.
        After a restart of the computer, a server that ran before is brought back.
        """
        if self._thrWorker is None:
            self._blnStartRequested = blnBack or (blnFirst and self.settings.objServer.blnStartWithApp)
            if self.objPaths.linked_players.is_file():
                self.objLinks.watch()
            self._thrWorker = threading.Thread(target=self._loop, name="engine", daemon=True)
            self._thrWorker.start()

    def close(self) -> None:
        """Stop this app's own work. The Palworld server keeps running."""
        self._objClosing.set()
        self._objWake.set()
        objTask = self._objTask
        if objTask is not None:
            objTask.cancel()
        self.objTransfers.close()
        if self._thrWorker is not None:
            self._thrWorker.join(timeout=10)
        self.objFeatures.stop_all()
        self.objDoor.close()

    def wake(self) -> None:
        """Makes the background loop look now instead of in a few seconds."""
        self._objWake.set()

    def watch_players(self, strName: str, blnWanted: bool) -> None:
        """The player list is only requested while something is using it."""
        if blnWanted:
            self._setPlayerWatchers.add(strName)
            self._objWake.set()
        else:
            self._setPlayerWatchers.discard(strName)

    # The loop

    def _loop(self) -> None:
        """The background loop: look at the server, then give every feature its turn."""
        while not self._objClosing.is_set():
            dblBegan = time.monotonic()
            try:
                if self._blnFeaturesDirty:
                    self._blnFeaturesDirty = False
                    self.objFeatures.sync()
                self._observe()
                if self._blnStartRequested:
                    self._blnStartRequested = False
                    self._start_with_app()
                self.objFeatures.tick(time.time())
                self.objWebsite.tick(time.time())
                self.objUsage.tick(time.time())
                self.objDoor.tick(time.time())
            except Exception:
                logApp.exception("The engine loop failed once and will continue")
            dblPause = self._dblPoll if self.objSnapshot.running or self._objTask else max(self._dblPoll, 5.0)
            self._objWake.wait(max(0.2, dblPause - (time.monotonic() - dblBegan)))
            self._objWake.clear()

    def _start_with_app(self) -> None:
        """Starts the server when the app opens, if the user wants that."""
        if self.objSnapshot.enmState is State.STOPPED:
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
                dblRestartAt=self._due("scheduled_restart"),
                dblBackupAt=self._due("backups"),
                intSettingsWaiting=self._count_waiting(),
            )
        )

    def _keep_guard_settings(self, objGuard: Guard) -> None:
        """Puts settings back that PalDefender reset while it started, and lets it read them again."""
        try:
            lstLost = objGuard.put_back()
        except (GuardError, OSError) as excError:
            logApp.warning("PalDefender's settings could not be compared: %s", excError)
            return
        if not lstLost:
            return

        def reload() -> None:
            """Waits until PalDefender listens. If it never does, the settings count from the next start."""
            for _ in range(15):
                if (fncReload := self._way_to_reload()) is not None:
                    fncReload()
                    break
                if self._objClosing.wait(2):
                    return
            strWhat = ", ".join(lstLost[:6]) + (" and more" if len(lstLost) > 6 else "")
            self.announce_event(Kind.NOTE, "PalDefender reset some settings, and they were put back", strWhat, Level.INFO)

        self.background(reload, "paldefender-settings")

    def _count_waiting(self) -> int:
        """Counts the changes that wait for the server to stop."""
        if self.objWorld is None or self.objTuning is None or self.objGuard is None:
            return 0
        return len(self.objWorld.pending()) + len(self.objTuning.dicWaiting) + len(self.objGuard.dicWaiting)

    def _apply_limits(self) -> None:
        """Applies the chosen cores and priority again every half minute, because the game can reset them."""
        objLaunch, dblNow = self.settings.objServer.objLaunch, time.monotonic()
        blnWanted = bool(objLaunch.intCores) or objLaunch.strPriority != "normal"
        if self.objProcess is not None and dblNow >= self._dblLimitsAt and (blnWanted or self._blnLimited):
            self._dblLimitsAt = dblNow + 30
            self._blnLimited = blnWanted
            self.objProcess.apply_limits(objLaunch)

    def _keep_fast(self) -> None:
        """Tells the system once for each start that the server is not to be slowed down."""
        prcServer = self.objProcess.find() if self.objProcess is not None else None
        if prcServer is not None and prcServer.pid != self._intFastPid:
            self._intFastPid = prcServer.pid
            power.full_speed(prcServer.pid)

    def _lift_bans(self) -> None:
        """Removes bans whose time is up."""
        dicBans, dblNow = self.settings.dicTimedBans, time.time()
        for strUserId in [strUserId for strUserId, dblUntil in dicBans.items() if dblUntil <= dblNow]:
            try:
                self.unban(strUserId)
            except RestError:
                return

    def _due(self, strFeatureId: str) -> float | None:
        """The next moment a feature plans to act."""
        objRuntime = self.objFeatures.get(strFeatureId)
        return objRuntime.dblDueAt if objRuntime is not None else None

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

    def _publish(self, objSnapshot: Snapshot) -> None:
        """Keeps the newest picture of the server and sends it to everyone who listens."""
        self.objSnapshot = objSnapshot
        self.objBus.publish(objSnapshot)

    def _task_view(self) -> TaskView | None:
        """The running job, in the form the window shows."""
        objTask = self._objTask
        return TaskView(objTask.strName, objTask.strDetail, objTask.dblPercent, objTask.blnCanCancel) if objTask else None

    def _task_changed(self, _objTask: Task) -> None:
        """Shows the progress of a job without waiting for the next look."""
        objCurrent = self.objSnapshot
        objView = self._task_view()
        if objView != objCurrent.objTask:
            self._publish(replace(objCurrent, objTask=objView, enmState=self._enmTaskState or objCurrent.enmState))

    def _server_vanished(self, intCode: int | None) -> None:
        """The server is gone without being asked: works out if that was a crash and says so."""
        objRuntime = self.objFeatures.get("crash_restart")
        if intCode == 0 and not self.settings.objCrash.blnRestartAfterCleanExit:
            self.announce_event(Kind.STOPPED, "Server stopped", "It was closed from inside the game or its own window.")
            return
        strDetail = "It closed without being asked to."
        if intCode is not None and intCode < 0 and not WINDOWS:
            strDetail += f" Signal {-intCode}."
        elif intCode is not None:
            strDetail += (
                f" Exit code {intCode & 0xFFFFFFFF:#x}." if intCode < 0 or intCode > 255 else f" Exit code {intCode}."
            )
        if self._undo_addons():
            with contextlib.suppress(Busy):
                self.start_server()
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

    def _undo_addons(self) -> bool:
        """Goes back to the add-ons from before, when the server does not run with the new ones. Says if it did."""
        if not self._blnTrial or self.objLayout is None:
            return False
        self._blnTrial = False
        lstSaid = []
        for objAddon in self.objAddons.on_trial():
            try:
                strVersion = self.objAddons.go_back(objAddon, self.objLayout)
            except (OSError, ValueError) as excError:
                self.report_problem(f"{objAddon.strName} could not be put back", str(excError))
                continue
            strWords = f"version {strVersion} was put back" if strVersion else "it was taken out again"
            lstSaid.append(f"{objAddon.strName}: {strWords}")
        if not lstSaid:
            return False
        self.announce_event(
            Kind.NOTE,
            "The server did not run with a new add-on",
            f"{', '.join(lstSaid)}. The server starts again without the new version.",
            Level.WARNING,
        )
        self.objBus.publish(SettingsChanged())
        return True

    def guard_refused(self) -> bool:
        """Says if PalDefender could not start the last time and took the server down with it."""
        if self.objGuard is None or self.objProcess is None or self.objProcess.running():
            return False
        return self.objGuard.refused(self.objProcess.pthLogFile)

    def start_without_guard(self) -> Task:
        """Lets the server run even when PalDefender cannot, and starts it."""
        self.change_guard_settings({"exitServerOnStartupFailure": "False"})
        return self.start_server()

    # Events

    def announce_event(self, strKind: str, strTitle: str, strDetail: str = "", strLevel: str = Level.INFO) -> None:
        """Records an event and sends it to everyone who listens."""
        objEvent = Event(strKind, strTitle, strDetail, strLevel, strBy=whom.who())
        self.objHistory.add(objEvent)
        logApp.info("%s: %s %s", strKind, strTitle, strDetail)
        self.objBus.publish(objEvent)

    def report_problem(self, strTitle: str, strDetail: str = "") -> None:
        """Records that something went wrong."""
        self.announce_event(Kind.TASK_FAILED, strTitle, strDetail, Level.ERROR)

    def background(self, fncWork: Callable[[], None], strName: str, *, blnHeavy: bool = False) -> threading.Thread:
        """Runs a small piece of work beside everything else. Heavy work gives way to the game."""

        def run() -> None:
            """Does the work and writes a failure to the log instead of losing it."""
            if blnHeavy:
                power.go_quiet()
            try:
                fncWork()
            except Exception:
                logApp.exception("Background work failed: %s", strName)

        thrWorker = threading.Thread(target=whom.carry(run), name=strName, daemon=True)
        thrWorker.start()
        return thrWorker

    # Jobs. Only one can change the server at a time.

    @property
    def busy(self) -> bool:
        """Says if a job is running."""
        return self._objTask is not None

    def _begin(
        self, strName: str, enmState: State | None, fncWork: Callable[[Task], None], *, blnCanCancel: bool = True
    ) -> Task:
        """Starts a job in the background. Only one can run at a time."""
        with self._lckGuard:
            if self._objClosing.is_set():
                raise Busy("The app is closing.")
            if self._objTask is not None:
                raise Busy(f"Wait for this to finish first: {self._objTask.strName}.")
            objTask = Task(strName, self._task_changed, blnCanCancel=blnCanCancel)
            objTask.objTransfers = self.objTransfers
            self._objTask = objTask
            self._enmTaskState = enmState

        def run() -> None:
            """Does the job, turns every failure into an event and always tidies up."""
            try:
                fncWork(objTask)
            except Cancelled:
                objTask.strProblem = "It was cancelled."
                self.announce_event(Kind.NOTE, f"{strName} was cancelled")
            except PROBLEMS as excError:
                logApp.warning("%s failed", strName, exc_info=True)
                objTask.strProblem = str(excError) or "It did not finish."
                self._job_failed(strName, str(excError))
            except Exception as excError:
                logApp.exception("%s failed unexpectedly", strName)
                objTask.strProblem = "Something unexpected went wrong."
                self._job_failed(strName, f"Unexpected problem: {excError}")
            finally:
                with self._lckGuard:
                    self.objEnded = Ended(self.objEnded.intNumber + 1, strName, objTask.strProblem)
                    self._objTask = None
                    self._enmTaskState = None
                    self._blnExpectExit = False
                objTask.objFinished.set()
                self._objWake.set()

        threading.Thread(target=whom.carry(run), name="job", daemon=True).start()
        self._objWake.set()
        return objTask

    def begin(self, strName: str, fncWork: Callable[[Task], None]) -> Task:
        """Starts a job of another part of the app."""
        return self._begin(strName, None, fncWork)

    def _job_failed(self, strName: str, strDetail: str) -> None:
        """Records that a job failed, as a backup problem when it was a backup."""
        enmKind = Kind.BACKUP_FAILED if strName.startswith("Backing up") else Kind.TASK_FAILED
        self.announce_event(enmKind, f"{strName} did not finish", strDetail, Level.ERROR)

    def cancel(self) -> None:
        """Asks the running job to stop."""
        objTask = self._objTask
        if objTask is not None:
            objTask.cancel()

    def _need(self) -> tuple[ServerLayout, ServerProcess, WorldConfig]:
        """The parts that only exist for a server on this computer, or a clear reason why not."""
        if self.distant:
            raise LaunchError("This server runs on another computer, so that has to be done there.")
        if self.objLayout is None or self.objProcess is None or self.objWorld is None:
            raise LaunchError("Choose or install a server first.")
        return self.objLayout, self.objProcess, self.objWorld

    def _uses_files(self) -> bool:
        """Says if the server runs at this very moment. The snapshot alone can be a few seconds old."""
        return self.objSnapshot.running and self._need()[1].running()

    def need_server(self) -> tuple[ServerLayout, ServerProcess, WorldConfig]:
        """The same for other parts of the app."""
        return self._need()

    def start_server(self) -> Task:
        """Starts the server."""
        fncUp = self._bring_up_distant if self.distant else self._bring_up
        return self._begin("Starting the server", State.STARTING, lambda objTask: fncUp(objTask, "Server started"))

    @property
    def can_start(self) -> bool:
        """Says if there is a way to start the server from here."""
        return not self.distant or self.objHelper is not None

    def stop_server(self, intSeconds: int = 0, *, strReason: str = "") -> Task:
        """Warns the players, saves the world and stops the server."""
        self._forget_plans()

        def work(objTask: Task) -> None:
            """The job itself."""
            if self.distant:
                self._bring_down_distant(objTask, intSeconds, strReason or "Server closing")
            else:
                self._bring_down(objTask, intSeconds, strReason or "Server closing")
            self.announce_event(Kind.STOPPED, "Server stopped", strReason)

        return self._begin("Stopping the server", State.STOPPING, work)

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

        return self._begin("Ending the server", State.STOPPING, work, blnCanCancel=False)

    def _forget_plans(self) -> None:
        """A deliberate stop also calls off any planned crash restart."""
        if (objCrash := self.objFeatures.get("crash_restart")) is not None:
            objCrash.cancel()

    def restart_server(self, intSeconds: int = 0, *, strReason: str = "", blnBackUp: bool | None = None) -> Task:
        """Stops and starts the server, with a backup in between if the user wants one."""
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
            self._bring_up(objTask, "Server restarted")

        return self._begin("Restarting the server", State.STOPPING, work)

    def install_server(self, pthFolder: Path | None = None, *, intSeconds: int = 0) -> Task:
        """Install, update or repair. A running server is stopped first and started again after."""
        if self.distant and pthFolder is None:
            return self._update_distant(intSeconds)
        if self.settings.objServerUpdate.blnStay and pthFolder is None and self.objLayout and self.objLayout.installed:
            strHave = self.objVersions.know(versions.identify(self.objLayout)).title
            raise LaunchError(
                f"The server stays on the one it has ({strHave}). Turn that off under Updates, Palworld versions."
            )
        objWay = self.settings.objServer.objWay
        if not ways.can_host(objWay):
            raise LaunchError("Palworld has no server for a Mac. Choose a container on Server setup, How it runs.")
        pthTarget = pthFolder or (self.objLayout.pthRoot if self.objLayout else None)
        if pthTarget is None:
            raise LaunchError("Choose a folder for the server first.")
        objTarget = ways.layout(pthTarget, objWay)
        blnFresh = not objTarget.installed
        objWorker = ways.make(objTarget, objWay, self.objPaths.pthRoot, self.objPaths.logs) if blnFresh else self.objProcess
        assert objWorker is not None
        if strProblem := objWorker.problem():
            raise LaunchError(strProblem)

        def work(objTask: Task) -> None:
            """The job itself: stop, back up, install, and start again if it was running."""
            strBefore = self.objLayout.installed_build() if self.objLayout else ""
            with self._pause(objTask, "Server updating", intSeconds, blnStartAnyway=True):
                self._enmTaskState = State.INSTALLING
                if not blnFresh and self.objLayout is not None and saves.list_worlds(self.objLayout):
                    self._backup_or_warn(objTask, "update")
                if not blnFresh:
                    self._keep_version(objTask)
                with self.lckSteamLock:
                    objWorker.install(self.steamcmd, objTask, lambda strLine: self.objBus.publish(LogLine(strLine)))
                if self.objLayout is not None and strBefore != self.objLayout.installed_build():
                    self._renew_guard(objTask)
            if blnFresh:
                self.settings.objServer.strFolder = str(pthTarget)
                self.settings.objServer.strAddress = ""
                self._bind_server()
                assert self.objWorld is not None
                self.objWorld.write(self.objWorld.connection_changes())
                self.objStore.save()
                self.objBus.publish(SettingsChanged())
                self.announce_event(Kind.UPDATED, "Server installed", f"In {pthTarget}", Level.GOOD)
                return
            strAfter = self.objLayout.installed_build() if self.objLayout else ""
            blnChanged = bool(strAfter) and strBefore != strAfter
            strDetail = f"Build {strAfter}" if blnChanged else "It already had the newest version. Its files were checked."
            self.announce_event(
                Kind.UPDATED, "Server updated" if blnChanged else "Server is up to date", strDetail, Level.GOOD
            )

        strName = "Installing the server" if blnFresh else "Updating the server"
        return self._begin(strName, State.INSTALLING, work)

    def _keep_version(self, objTask: Task) -> None:
        """Keeps the installed version before a newer one takes its place. It is a help, so nothing waits for it."""
        objLayout, intKeep = self.objLayout, self.settings.objServerUpdate.intKeepVersions
        if objLayout is None or not intKeep or not self.can_keep_versions:
            return
        try:
            objTask.update("Looking for the newest version")
            with self.lckSteamLock:
                strNewest = self.steamcmd.latest_build(objTask)
            if strNewest in ("", objLayout.installed_build()):
                return
            objTask.update("Keeping the old version", 0.0)
            versions.keep(objLayout, objTask)
            versions.thin(objLayout, self.objVersions, intKeep)
        except (VersionError, SteamError) as excError:
            self.announce_event(Kind.NOTE, "The old version was not kept", str(excError), Level.WARNING)

    @property
    def can_keep_versions(self) -> bool:
        """Says if older versions can be kept and used. AMP and the panels look after their servers' files themselves."""
        return self.objLayout is not None and not self.distant and self.settings.objServer.objWay.strWay != "kept"

    @property
    def can_fetch_versions(self) -> bool:
        """Says if Steam can be asked for older versions here. Its program does not run on a Mac or an ARM processor."""
        return self.can_keep_versions and not MAC and not ways.arm()

    def world_for(self, objKept: versions.Kept) -> tuple[bool, Backup | None]:
        """Says if the world was played with a newer version than this one, and which backup is from before that."""
        assert self.objLayout is not None
        strWorldId, strName = saves.active_world(self.objLayout), objKept.objVersion.called
        if not strName or not versions.newer(self.objVersions.played_with(strWorldId), strName):
            return False, None
        tupTurn = self.objVersions.played_until(strWorldId, strName)
        if tupTurn is None:
            return True, None
        lstFit = [
            objBackup
            for objBackup in backup.list_backups(self.backup_folder)
            if tupTurn[0] <= objBackup.dblMadeAt < tupTurn[1]
        ]
        return True, max(lstFit, key=lambda objBackup: objBackup.dblMadeAt, default=None)

    def sign_in_to_steam(self) -> Task:
        """Opens SteamCMD in a window of its own. The password is typed there, and this app never sees it."""

        def work(objTask: Task) -> None:
            """The job itself."""
            lstCommand = self.steamcmd.sign_in_command(self.settings.objServerUpdate.strSteamAccount)
            self.steamcmd.ensure(objTask)
            if not open_console(lstCommand, self.steamcmd.pthFolder):
                raise SteamError(f"No window could be opened. Use this in a terminal: {shlex.join(lstCommand)}")

        return self._begin("Opening Steam's sign-in", None, work)

    def use_version(self, objKept: versions.Kept, objWorld: Backup | None = None) -> Task:
        """Goes back to an older version, and to the world of that time when a backup is given."""

        def work(objTask: Task) -> None:
            """The job itself."""
            objLayout = self._need()[0]
            strBefore = self.objVersions.know(versions.identify(objLayout)).title
            with self._pause(objTask, "Palworld version changing", blnStartAnyway=True):
                if saves.list_worlds(objLayout):
                    # Without a backup there is no way back for the world, so this one has to work.
                    # The older ones stay for now, because one of them may be wanted in a moment.
                    backup.create(objLayout, self.backup_folder, "version", objTask)
                objTask.update("Changing the version", blnCanCancel=False)
                versions.swap(objLayout, objKept)
                # The next look for updates would undo it at once.
                self.settings.objServerUpdate.blnStay = True
                self.objStore.save()
                self.objBus.publish(SettingsChanged())
                if objWorld is not None:
                    backup.restore(objLayout, objWorld.pthLocation, objTask)
            self.announce_event(
                Kind.UPDATED,
                "Palworld version changed",
                f"{strBefore} was replaced by {objKept.objVersion.title}.",
                Level.GOOD,
            )

        return self._begin("Changing the Palworld version", State.STOPPING, work)

    def fetch_version(self, strManifest: str) -> Task:
        """Gets an older version from Steam, with the account that signed in. It is only put beside the others."""

        def work(objTask: Task) -> None:
            """The job itself."""
            objLayout = self._need()[0]
            check_space(objLayout, blnMore=True)
            intDepot = versionlist.depot(objLayout.blnWindows)
            with self.lckSteamLock:
                pthCame = SteamCmd(self.steamcmd.pthFolder).fetch_older(
                    self.settings.objServerUpdate.strSteamAccount,
                    intDepot,
                    strManifest,
                    objTask,
                    lambda strLine: self.objBus.publish(LogLine(strLine)),
                )
            objTask.update("Putting it beside the others", blnCanCancel=False)
            versions.take_in(objLayout, pthCame, strManifest)
            strTitle = versions.Version("", strManifest).title
            self.announce_event(Kind.NOTE, "An older Palworld is here", f"{strTitle} can be used now.", Level.GOOD)

        return self._begin("Getting an older Palworld", None, work)

    def back_up(self, strReason: str = "manual") -> Task:
        """Backs up the world."""
        return self._begin("Backing up the world", None, lambda objTask: self._backup(objTask, strReason))

    def restore(self, objItem: Backup) -> Task:
        """Puts a backup back, after backing up the world as it is now."""

        def work(objTask: Task) -> None:
            """The job itself."""
            objLayout = self._need()[0]
            with self._pause(objTask, "Restoring a backup"):
                if saves.list_worlds(objLayout):
                    backup.create(objLayout, self.backup_folder, "restore", objTask)
                backup.restore(objLayout, objItem.pthLocation, objTask)
                strWhen = text.when(objItem.dblMadeAt)
                self.announce_event(Kind.RESTORED, "World restored", f"From the backup made {strWhen}", Level.GOOD)

        return self._begin("Restoring the world", State.STOPPING, work)

    def switch_world(self, strWorldId: str) -> Task:
        """Lets the server load another world."""

        def work(objTask: Task) -> None:
            """The job itself."""
            objLayout = self._need()[0]
            with self._pause(objTask, "Switching worlds"):
                saves.set_active_world(objLayout, strWorldId)
                self.announce_event(Kind.NOTE, "World switched", f"The server now loads {strWorldId}")

        return self._begin("Switching worlds", State.STOPPING, work)

    def import_world(self, pthSource: Path) -> Task:
        """Copy a world in and load it. The one in use now is backed up first."""

        def work(objTask: Task) -> None:
            """The job itself."""
            objLayout = self._need()[0]
            with self._pause(objTask, "Switching worlds"):
                if saves.list_worlds(objLayout):
                    backup.create(objLayout, self.backup_folder, "import", objTask)
                strWorldId = saves.import_world(objLayout, pthSource, objTask)
                saves.set_active_world(objLayout, strWorldId)
                self.announce_event(Kind.NOTE, "World added", "The server now loads it.", Level.GOOD)

        return self._begin("Adding a world", State.STOPPING, work)

    def set_options_aside(self, pthWorld: Path) -> Task:
        """Moves WorldOption.sav away, because it overrules the settings file."""

        def work(objTask: Task) -> None:
            """The job itself."""
            with self._pause(objTask, "Changing settings"):
                saves.set_options_aside(pthWorld)
                strDetail = "World settings apply to it again."
                self.announce_event(Kind.NOTE, "The world's own settings were set aside", strDetail)

        return self._begin("Setting the world's own settings aside", State.STOPPING, work)

    # Community tools

    def install_addon(self, *tupAddons: Addon) -> Task:
        """Downloads and installs add-ons, in the order they are given. A running server restarts once to load them."""
        strNames = " and ".join(objAddon.strName for objAddon in tupAddons)

        def put(objTask: Task, objAddon: Addon, objPause: contextlib.AbstractContextManager[None] | None = None) -> None:
            """Installs one of them."""
            objLayout = None if objAddon is SAVE_TOOLS else self._need()[0]
            dicVersions[objAddon] = self.objAddons.install(objAddon, objLayout, objTask, objPause)

        def work(objTask: Task) -> None:
            """The job itself."""
            if tupAddons == (SAVE_TOOLS,):
                put(objTask, SAVE_TOOLS)
            else:
                self._need()
                objPause = self._pause(objTask, f"Server restarting for {strNames}", blnStartAnyway=True)
                self._blnTrial = True
                if len(tupAddons) == 1:
                    put(objTask, tupAddons[0], objPause)
                else:
                    with objPause:
                        for objAddon in tupAddons:
                            put(objTask, objAddon)
            for objAddon, strVersion in dicVersions.items():
                if self.objAddons.version(objAddon, self.objLayout) != strVersion:
                    raise LaunchError(f"The server does not run with {objAddon.strName} {strVersion}, so it was undone.")
                self.announce_event(Kind.UPDATED, f"{objAddon.strName} {strVersion} installed", "", Level.GOOD)
            self.objBus.publish(SettingsChanged())

        dicVersions: dict[Addon, str] = {}
        return self._begin(f"Installing {strNames}", None, work)

    def add_mod(self, pthFile: Path, objFrom: Origin | None = None, *, strReplaces: str = "") -> str:
        """Puts a mod from a file in the server, or a new version in the place of the old one. Says what happened.

        New files do not disturb a server that runs, so only a new version stops it for a moment. That is
        only possible inside a job, which is what renew_mod is for.
        """
        if self.fncCheckOwn is not None:
            self.fncCheckOwn(pthFile)
        return self._put_mod(pthFile, objFrom or Origin(pthFile.stem), strReplaces)

    def _put_mod(
        self,
        pthFile: Path,
        objFrom: Origin,
        strReplaces: str = "",
        objPause: contextlib.AbstractContextManager[None] | None = None,
    ) -> str:
        """Hands the file to the keeper of mods and tells everybody what was added."""
        objKept = self.objMods.put(
            self._need()[0],
            pthFile,
            objFrom,
            strReplaces=strReplaces,
            objPause=objPause,
            blnRunning=self.objSnapshot.running,
        )
        strName = f"{objKept.strName} {objKept.strVersion}".strip()
        strWhen = "It loads at the next restart." if objPause is None else ""
        if objKept.lstSpared:
            strKept = ", ".join(PurePosixPath(strFile).name for strFile in objKept.lstSpared)
            strWhen = f"Your own changes in {strKept} were kept. {strWhen}".strip()
        strTitle = f"Updated {strName}" if objKept.dicBefore else f"Added {strName}"
        self.announce_event(Kind.UPDATED if objKept.dicBefore else Kind.NOTE, strTitle, strWhen, Level.GOOD)
        self.objBus.publish(SettingsChanged())
        return f"{strTitle}. {strWhen}".strip()

    def _mod_arrived(self, pthFile: Path) -> None:
        """Puts a downloaded mod in the server, where it loads at the next start."""
        if self.objLayout is None:
            raise DownloadError("There is no server to put the mod in. The file is kept.")
        try:
            self._put_mod(pthFile, Origin(pthFile.stem))
        except ValueError as excError:
            raise DownloadError(f"{excError} The file is kept.") from excError

    def fetch_mod(self, objFile: ModFile, objFrom: Origin, *, strReplaces: str = "") -> Task:
        """Downloads a mod and puts it in the server."""

        def work(objTask: Task) -> None:
            """The job itself."""
            self._need()
            strEnding = PurePosixPath(urlsplit(objFile.strAddress).path).suffix.lower()
            with tempfile.TemporaryDirectory(prefix="xkpal-") as strTemporary:
                pthFile = download(
                    objFile.strAddress,
                    Path(strTemporary) / f"mod{strEnding if strEnding in ENDINGS else '.zip'}",
                    objTask,
                    intSize=objFile.intSize,
                    intLimit=2 * 1024**3,
                    strName=objFrom.strName,
                )
                self._renew(pthFile, objFrom, strReplaces, objTask)

        return self._begin(f"Getting {objFrom.strName}", None, work)

    def renew_mod(self, pthFile: Path, objFrom: Origin, strReplaces: str) -> Task:
        """Puts a new version, which is on this computer already, in the place of the old one."""

        def work(objTask: Task) -> None:
            """The job itself."""
            if self.fncCheckOwn is not None:
                self.fncCheckOwn(pthFile)
            self._renew(pthFile, objFrom, strReplaces, objTask)

        return self._begin(f"Updating {objFrom.strName}", None, work)

    def _renew(self, pthFile: Path, objFrom: Origin, strReplaces: str, objTask: Task) -> None:
        """Puts a mod in place inside a job. For a new version the server restarts."""
        objTask.update(f"Installing {objFrom.strName}", blnCanCancel=False)
        objPause = None
        if strReplaces and self._uses_files():
            objPause = self._pause(objTask, f"Server restarting to update {objFrom.strName}", blnStartAnyway=True)
        self._put_mod(pthFile, objFrom, strReplaces, objPause)

    def shown_mods(self) -> list[Shown]:
        """The mods as people think of them: everything that came in one file is one mod."""
        objLayout = self._need()[0]
        return gather(objLayout, mods.list_mods(objLayout), self.objMods)

    def undo_mod(self, objKept: Kept) -> Task:
        """Puts the version from before the last update of a mod back."""

        def work(objTask: Task) -> None:
            """The job itself."""
            with self._pause(objTask, f"Server restarting without the update of {objKept.strName}", blnStartAnyway=True):
                objBack = self.objMods.go_back(self._need()[0], objKept)
            self.announce_event(Kind.NOTE, f"{objBack.strName} {objBack.strVersion} was put back".replace("  ", " "))
            self.objBus.publish(SettingsChanged())

        return self._begin(f"Going back to the older {objKept.strName}", None, work)

    def switch_mod(self, objShown: Shown, blnOn: bool) -> None:
        """Turns everything that belongs to one mod on or off."""
        for objMod in objShown.tupMods:
            if objMod.can_switch and objMod.blnEnabled != blnOn:
                mods.switch(self._need()[0], objMod, blnOn)

    def remove_mod(self, objMod: mods.Mod) -> str:
        """Takes a mod out of the server, with everything that came with it. Returns the name of what went."""
        objLayout = self._need()[0]
        if self._uses_files():
            raise ValueError("Stop the server first. It is using its mods.")
        objKept = self.objMods.holder(objLayout, objMod.pthLocation)
        if objKept is not None:
            self.objMods.take_out(objLayout, objKept)
        else:
            mods.remove(objLayout, objMod)
        strName = objKept.strName if objKept is not None else objMod.strName
        self.announce_event(Kind.NOTE, f"{strName} was removed")
        self.objBus.publish(SettingsChanged())
        return strName

    def remove_addon(self, objAddon: Addon) -> Task:
        """Takes an add-on out again. A running server restarts without it."""

        def work(objTask: Task) -> None:
            """The job itself."""
            if objAddon is SAVE_TOOLS:
                self.objAddons.remove(objAddon, None)
            else:
                with self._pause(objTask, f"Server restarting without {objAddon.strName}", blnStartAnyway=True):
                    self.objAddons.remove(objAddon, self.objLayout)
            self.announce_event(Kind.NOTE, f"{objAddon.strName} removed", "Its settings and logs were left in place.")
            self.objBus.publish(SettingsChanged())

        return self._begin(f"Removing {objAddon.strName}", None, work)

    def _renew_guard(self, objTask: Task) -> None:
        """A new Palworld usually needs a new PalDefender. Without one the server may refuse to start."""
        if self.objGuard is None or not self.settings.objServerUpdate.blnGuardToo:
            return
        strHave = self.objAddons.version(PALDEFENDER, self.objLayout)
        if not strHave or self.objLayout is None:
            return
        try:
            if addons.latest(PALDEFENDER, self.objLayout.blnWindows).strVersion == strHave:
                return
            strVersion = self.objAddons.install(PALDEFENDER, self.objLayout, objTask)
            self._blnTrial = True
            self.announce_event(Kind.UPDATED, f"PalDefender {strVersion} is in place", "It was checked with the server.")
        except (DownloadError, OSError, ValueError) as excError:
            self.announce_event(Kind.TASK_FAILED, "PalDefender could not be updated", str(excError), Level.WARNING)

    def change_guard_settings(self, dicChanges: Mapping[str, str]) -> bool:
        """PalDefender's settings. Returns False when they wait for the next start.

        PalDefender can read its settings again while the server runs. Only when it does not
        answer are the changes kept aside, because it may write its own file as the server stops.
        """
        objProcess = self._need()[1]
        assert self.objGuard is not None
        if self._objTask is not None and self._enmTaskState is not None:
            raise Busy(f"Wait for this to finish first: {self._objTask.strName}.")
        fncReload: Callable[[], object] | None = None
        self._note_values("PalDefender", dicChanges, self.objGuard.raw())
        if objProcess.running():
            fncReload = self._way_to_reload()
            if fncReload is None:
                self.objGuard.hold(dicChanges)
                self._objWake.set()
                return False
        self.objGuard.write(dicChanges)
        self.share_guests()
        if fncReload is not None:
            fncReload()
        self._objWake.set()
        return True

    def guard_on_duty(self) -> Guard | None:
        """PalDefender, when the running server really loaded it.

        Being installed is not enough. After a Palworld update it may fail to load, and then the app
        has to do its own jobs again.
        """
        if self.objGuard is not None and self.objGuard.awake(self.objSnapshot.dblStartedAt):
            return self.objGuard
        return None

    def invite(self, strUserId: str, strName: str = "") -> None:
        """Puts a player on the list of invited players, and on PalDefender's list when it uses one."""
        self.settings.objGuests.dicAllowed[strUserId] = strName
        self.objStore.save()
        self.share_guests()

    def uninvite(self, strUserId: str) -> None:
        """Takes a player off both lists."""
        self.settings.objGuests.dicAllowed.pop(strUserId, None)
        self.objStore.save()
        self.share_guests(strUserId)

    def share_guests(self, *strRemoved: str) -> None:
        """Makes both lists of invited players the same. Does nothing while PalDefender lets everyone in."""
        if not duties.guard_checks_guests(self.objGuard):
            return
        assert self.objGuard is not None
        dicAllowed = self.settings.objGuests.dicAllowed
        lstNew = [strUserId for strUserId in self.objGuard.guests() if strUserId not in {*dicAllowed, *strRemoved}]
        if lstNew:
            dicAllowed.update(dict.fromkeys(lstNew, ""))
            self.objStore.save()
        if self.objGuard.set_guests(dicAllowed, strRemoved) and self.objSnapshot.running:
            fncReload = self._way_to_reload()
            if fncReload is not None:
                fncReload()

    def _way_to_reload(self) -> Callable[[], object] | None:
        """How PalDefender can be told to read its settings now: its own line, else the console."""
        assert self.objGuard is not None
        with contextlib.suppress(GuardError):
            objClient = self.objGuard.client()
            objClient.version()
            return objClient.reload
        with contextlib.suppress(RconError):
            if "paldefender" in self.run_command("version").lower():
                return lambda: self.run_command("reloadcfg")
        return None

    def edit_world(self, intSeconds: int = 0) -> Task:
        """Open the save editor on a stopped, backed-up world. The server stays off until the editor closes."""
        pthProgram = self.objAddons.target(SAVE_TOOLS, None) / "PalworldSaveTools.exe"
        if not pthProgram.is_file():
            raise LaunchError("Install PalworldSaveTools first.")

        def work(objTask: Task) -> None:
            """The job itself: back up, open the save editor and wait until it closes."""
            objLayout, _, _ = self._need()
            self._bring_down(objTask, intSeconds, "Server closing for changes to the world")
            pthLevel = objLayout.worlds / saves.active_world(objLayout) / "Level.sav"
            backup.create(objLayout, self.backup_folder, "edit", objTask)
            intBefore = pthLevel.stat().st_mtime_ns
            objTask.update("PalworldSaveTools is open. Close it when you are done.", blnCanCancel=False)
            self.objProcess.run_beside(pthProgram)
            blnChanged = pthLevel.stat().st_mtime_ns != intBefore
            strDetail = (
                "The world was changed. A backup from before is in your list." if blnChanged else "Nothing was changed."
            )
            self.announce_event(Kind.NOTE, "Save editor closed", strDetail, Level.GOOD if blnChanged else Level.INFO)

        return self._begin("Editing the world", State.STOPPING, work)

    # World settings

    def change_world_settings(self, dicChanges: Mapping[str, str]) -> bool:
        """Returns True when the changes are in place, False when they wait for the next start."""
        _, objProcess, objWorld = self._need()
        if self._objTask is not None and self._enmTaskState is not None:
            raise Busy(f"Wait for this to finish first: {self._objTask.strName}.")
        self._note_values("World setting", dicChanges, objWorld.raw(), SECRET_KEYS)
        if objProcess.running():
            objWorld.hold(dicChanges)
            self._objWake.set()
            return False
        objWorld.write(dicChanges)
        self._objWake.set()
        return True

    def _note_values(
        self, strWhat: str, dicChanges: Mapping[str, object], dicBefore: Mapping[str, str], setSecret: Collection[str] = ()
    ) -> None:
        """Writes down which values change, and never what a password is or was."""
        for strKey, varValue in dicChanges.items():
            strOld, strNew = dicBefore.get(strKey, ""), str(varValue)
            if strOld == strNew:
                continue
            blnHide = strKey in setSecret or "password" in strKey.lower() or "token" in strKey.lower()
            strDetail = "The new value is not shown." if blnHide else f"{strOld or 'not set'} to {strNew or 'nothing'}"
            objKnown = BY_KEY.get(strKey)
            self.announce_event(Kind.SETTING, f"{strWhat}: {objKnown.strLabel if objKnown else strKey}", strDetail[:300])

    def change_tuning(self, dicChanges: Mapping[str, object]) -> bool:
        """The server's speed, in Engine.ini. The answer means the same as for the world settings."""
        objProcess = self._need()[1]
        if self._objTask is not None and self._enmTaskState is not None:
            raise Busy(f"Wait for this to finish first: {self._objTask.strName}.")
        assert self.objTuning is not None
        blnRunning = objProcess.running()
        self._note_values("Speed", dicChanges, {})
        (self.objTuning.hold if blnRunning else self.objTuning.write)(dicChanges)
        self._objWake.set()
        return not blnRunning

    def check_settings(self) -> list[doctor.Finding]:
        """Looks for mistakes in the settings files."""
        objLayout, _, objWorld = self._need()
        assert self.objTuning is not None
        return doctor.check(objLayout, objWorld, self.objTuning, self.settings.objServer.objLaunch)

    def fix_settings(self, lstFindings: Sequence[doctor.Finding]) -> bool:
        """Put these right. Returns False when that waits for the next start."""
        _, objProcess, objWorld = self._need()
        if self._objTask is not None and self._enmTaskState is not None:
            raise Busy(f"Wait for this to finish first: {self._objTask.strName}.")
        assert self.objTuning is not None
        blnStopped = not objProcess.running()
        doctor.fix(lstFindings, objWorld, self.objTuning, self.settings.objServer.objLaunch, blnNow=blnStopped)
        self.save_settings()
        pthAside = next((objItem.pthWorld for objItem in lstFindings if objItem.pthWorld is not None), None)
        if pthAside is not None:
            self.set_options_aside(pthAside)
        return blnStopped or pthAside is not None

    # Steps shared by the jobs

    @contextlib.contextmanager
    def _pause(self, objTask: Task, strMessage: str, intSeconds: int = 0, *, blnStartAnyway: bool = False) -> Iterator[None]:
        """Stops the server for a piece of work and starts it again after, if it was running.

        When the work fails the server stays off, because its world may be half done. Work that
        does not touch the world says blnStartAnyway, so that players can always come back.
        """
        blnWasRunning = self.objProcess is not None and self.objProcess.running()
        if blnWasRunning:
            self._bring_down(objTask, intSeconds, strMessage)
        blnDone = False
        try:
            yield
            blnDone = True
        finally:
            blnUsable = self.objLayout is not None and self.objLayout.installed and not self._objClosing.is_set()
            if blnWasRunning and blnUsable and (blnDone or blnStartAnyway):
                self._bring_up(objTask, "Server started")

    @contextlib.contextmanager
    def pause(self, objTask: Task, strMessage: str) -> Iterator[None]:
        """Stops the server for a job of another part of the app, which must leave the world whole when it fails."""
        with self._lckGuard:
            enmBefore, self._enmTaskState = self._enmTaskState, State.STOPPING
        try:
            with self._pause(objTask, strMessage, blnStartAnyway=True):
                yield
        finally:
            with self._lckGuard:
                self._enmTaskState = enmBefore

    def _port_free(self, intPort: int, objKind: socket.SocketKind) -> bool:
        """Says if a port is free on this computer."""
        with socket.socket(socket.AF_INET, objKind) as sckProbe:
            try:
                sckProbe.bind(("0.0.0.0", intPort) if objKind is socket.SOCK_DGRAM else ("127.0.0.1", intPort))
            except OSError:
                return False
        return True

    def _bring_up(self, objTask: Task, strTitle: str) -> None:
        """Writes the waiting settings, starts the server and waits until it runs."""
        _, objProcess, objWorld = self._need()
        self._enmTaskState = State.STARTING
        self._blnExpectExit = True
        objTask.update("Getting the world settings ready", blnCanCancel=True)
        if objProcess.running():
            raise LaunchError("The server is already running.")
        self._write_settings(objWorld)
        if (objCheck := self.objFeatures.get("world_check")) is not None:
            objCheck.before_start(objTask)
        if self.objPaths.linked_players.is_file():
            self.objLinks.before_start(objTask)
        intPort = self.settings.objServer.objLaunch.intPort
        if (objSleeper := self.objFeatures.get("sleep")) is not None:
            objSleeper.release()
        for _ in range(10):
            if self._port_free(intPort, socket.SOCK_DGRAM):
                break
            objTask.sleep(1)
        else:
            raise LaunchError(f"Port {intPort} is already in use by another program.")
        if strProblem := objProcess.problem():
            raise LaunchError(strProblem)
        objProcess.get_ready(objTask)
        objProcess.tupInnerPorts = self._inner_ports(objWorld)
        objTask.update("Starting", blnCanCancel=False)
        dblAsked = time.time()
        objProcess.start(
            self.settings.objServer.objLaunch,
            blnMapData=self.objFeatures.is_on("world_map"),
            dicEnvironment=self.objGuard.environment() if self.objGuard else None,
        )
        dblEnd, dblSeen = time.monotonic() + objProcess.dblPatience, 0.0
        while time.monotonic() < dblEnd:
            objTask.sleep(0.25)
            if objProcess.running():
                # It is watched a little longer, because a bad mod ends the server in its first seconds.
                dblSeen = dblSeen or time.monotonic()
                if time.monotonic() - dblSeen > 4.5:
                    break
            elif objProcess.exit_code() is not None:
                break
        if not objProcess.running():
            intCode = objProcess.exit_code()
            if self._undo_addons():
                self._bring_up(objTask, strTitle)
                return
            if self.guard_refused():
                raise LaunchError(
                    "PalDefender could not start and closed the server. The PalDefender page has two ways out."
                )
            self._look_into(intCode, dblAsked)
            raise LaunchError(f"The server closed right after starting (exit code {intCode}). Open Console to see why.")
        self._blnWasRunning = True
        self._blnExpectExit = False
        self.announce_event(Kind.STARTED, strTitle, f"Port {intPort}", Level.GOOD)

    def _inner_ports(self, objWorld: WorldConfig) -> tuple[int, ...]:
        """The ports of the control connections, which only this computer may reach."""
        dicValues = objWorld.raw()
        lstWords = [dicValues.get(strName, "").strip() for strName in ("RESTAPIPort", "RCONPort")]
        lstPorts = [int(strWord) for strWord in lstWords if strWord.isdecimal()]
        if self.objGuard is not None and self.objGuard.installed:
            lstPorts.append(self.objGuard.line_port())
        return tuple(sorted({intPort for intPort in lstPorts if intPort}))

    def _write_settings(self, objWorld: WorldConfig) -> None:
        """Everything that waited, and a file the server can read. It would drop a damaged one without a word."""
        lstDamage = [] if objWorld.blnWhole else objWorld.found().lstDamage
        if lstDamage:
            objWorld.write({})
            strWords = "; ".join(lstDamage)
            strDetail = f"What was wrong: {strWords}. The old file is beside it, ending in .before-repair."
            self.announce_event(Kind.NOTE, "The world settings file was repaired", strDetail, Level.GOOD)
        elif not objWorld.apply_waiting() and not objWorld.objLayout.world_settings.is_file():
            objWorld.write({})
        for objOther in (self.objTuning, self.objGuard):
            if objOther is not None:
                objOther.apply_waiting()
        if self.objGuard is not None and self.objGuard.installed:
            self.objGuard.remember()

    def _bring_down(self, objTask: Task, intSeconds: int, strMessage: str) -> None:
        """Saves the world and stops the server, by force only if it does not answer."""
        _, objProcess, objWorld = self._need()
        if not objProcess.running():
            self._after_down(objWorld)
            return
        objClient: RestClient | None = None
        try:
            objClient = self.client(dblTimeout=10)
            objClient.metrics()
        except RestError:
            objClient = None
        if objClient is not None:
            # It answers, so it runs with its add-ons. What makes it crash later is something else.
            self.objAddons.passed()
            self._count_down(objTask, objClient, intSeconds, strMessage)
            objTask.update("Saving the world", blnCanCancel=False)
            self._blnExpectExit = True
            with contextlib.suppress(RestError):
                objClient.save()
            objTask.update("Waiting for the server to close", blnCanCancel=False)
            try:
                # Whoever else keeps the server would start it again after a normal shutdown, so that program is asked.
                if objProcess.blnKept:
                    objProcess.close()
                else:
                    objClient.shutdown(1, strMessage)
            except RestError:
                if objProcess.running():
                    objProcess.close()
        else:
            objTask.update("Asking the server to close", blnCanCancel=False)
            self._blnExpectExit = True
            objProcess.close()
        if not objProcess.wait_gone(self.settings.objServer.intStopTimeout):
            objProcess.kill()
            self.announce_event(
                Kind.NOTE,
                "Server had to be ended",
                f"It did not close within {self.settings.objServer.intStopTimeout} seconds.",
                Level.WARNING,
            )
        self._after_down(objWorld)

    def _update_distant(self, intSeconds: int) -> Task:
        """Lets the panel on the other computer update the server there."""

        def work(objTask: Task) -> None:
            """The job itself: stop, let the panel update it, and start it again if it was running."""
            if self.objHelper is None:
                self._need()
            assert self.objHelper is not None
            blnWasRunning = self._blnWasRunning
            if blnWasRunning:
                self._bring_down_distant(objTask, intSeconds, "Server updating")
            objTask.update(f"{self.objHelper.strTitle} updates the server", blnCanCancel=True)
            if not self.objHelper.update():
                raise LaunchError(
                    f"{self.objHelper.strTitle} updates the server when it starts, so there is no separate update."
                )
            objTask.sleep(5)
            while self.objHelper.phase() is ways.Phase.WORKING:
                objTask.sleep(3)
            self.announce_event(Kind.UPDATED, "Server updated", f"By {self.objHelper.strTitle}", Level.GOOD)
            if blnWasRunning:
                self._bring_up_distant(objTask, "Server started")

        return self._begin("Updating the server", State.INSTALLING, work)

    def _bring_up_distant(self, objTask: Task, strTitle: str) -> None:
        """Lets the panel on the other computer start the server, and waits until it answers."""
        if self.objHelper is None:
            raise LaunchError(
                "This server runs on another computer. To start it from here, connect AMP or a panel on Server setup."
            )
        if strProblem := self.objHelper.problem():
            raise LaunchError(strProblem)
        objTask.update(f"Asking {self.objHelper.strTitle} to start the server", blnCanCancel=False)
        self._blnExpectExit = True
        self.objHelper.start()
        objTask.update("Waiting for the server to answer", blnCanCancel=True)
        dblEnd = time.monotonic() + 240
        while True:
            objTask.sleep(2)
            try:
                self.client(dblTimeout=3).metrics()
                break
            except WrongPassword:
                raise
            except RestError as excError:
                if time.monotonic() > dblEnd:
                    raise LaunchError(
                        f"{self.objHelper.strTitle} started it, but the server does not answer yet."
                    ) from excError
        self._blnWasRunning, self._blnExpectExit = True, False
        self.announce_event(Kind.STARTED, strTitle, f"By {self.objHelper.strTitle}", Level.GOOD)

    def _bring_down_distant(self, objTask: Task, intSeconds: int, strMessage: str) -> None:
        """The same for a server on another computer, which can only be asked."""
        objClient = self.client(dblTimeout=10)
        objClient.metrics()
        self._count_down(objTask, objClient, intSeconds, strMessage)
        objTask.update("Saving the world", blnCanCancel=False)
        objClient.save()
        objTask.update("Waiting for the server to close", blnCanCancel=False)
        self._blnExpectExit = True
        # The panel would start the server again after a normal shutdown, so it is asked to stop it.
        if self.objHelper is not None:
            self.objHelper.stop()
        else:
            objClient.shutdown(1, strMessage)
        for _ in range(self.settings.objServer.intStopTimeout):
            objTask.sleep(1)
            try:
                self.client(dblTimeout=2).metrics()
            except RestError:
                return
        raise RestError("The server was asked to close, but it is still answering.")

    def _after_down(self, objWorld: WorldConfig) -> None:
        """Writes the changes that were waiting for the server to stop."""
        self._blnWasRunning = False
        for objWaiting in (objWorld, self.objTuning, self.objGuard):
            if objWaiting is not None:
                objWaiting.apply_waiting()
        self.objSpeeds.keep()
        self.objNeeds.keep()

    def _count_down(self, objTask: Task, objClient: RestClient, intSeconds: int, strMessage: str) -> None:
        """Counts down in the game so that players can get to safety."""
        if intSeconds <= 0:
            return
        dblDeadline = time.monotonic() + intSeconds
        for intMark in warning_marks(intSeconds):
            while (dblLeft := dblDeadline - time.monotonic()) > intMark:
                objTask.update(f"{strMessage} in {text.duration(dblLeft)}")
                objTask.sleep(min(1.0, dblLeft - intMark))
            with contextlib.suppress(RestError):
                objClient.announce(f"{strMessage} in {text.duration(intMark)}")
        while (dblLeft := dblDeadline - time.monotonic()) > 0:
            objTask.update(f"{strMessage} in {text.duration(dblLeft)}")
            objTask.sleep(min(1.0, dblLeft))

    def _backup(self, objTask: Task, strReason: str) -> Backup:
        """Makes a backup, tidies old ones and copies it to the second folder."""
        objLayout, objProcess, _ = self._need()
        if objProcess.running():
            with contextlib.suppress(RestError):
                objTask.update("Saving the world")
                self.client().save()
                objTask.sleep(1)
        objMade = backup.create(objLayout, self.backup_folder, strReason, objTask)
        objOptions = self.settings.objBackup
        backup.tidy(self.backup_folder, objOptions)
        if strElsewhere := objOptions.strCopyTo.strip():
            objTask.update("Copying the backup to the second folder")
            try:
                backup.copy_elsewhere(objMade, Path(strElsewhere))
                backup.tidy(Path(strElsewhere), objOptions)
            except (OSError, BackupError) as excError:
                self.announce_event(Kind.BACKUP_FAILED, "Second copy failed", str(excError), Level.WARNING)
        self.announce_event(Kind.BACKUP_DONE, "Backup finished", text.size(objMade.intSize), Level.GOOD)
        return objMade

    def _backup_or_warn(self, objTask: Task, strReason: str) -> None:
        """A failed backup is reported but never leaves the server down."""
        try:
            self._backup(objTask, strReason)
        except (BackupError, OSError) as excError:
            self.announce_event(Kind.BACKUP_FAILED, "Backup failed", str(excError), Level.ERROR)

    # Live controls

    def say(self, strMessage: str) -> None:
        """Sends a message to everyone in the game."""
        self.client().announce(strMessage)

    def private_line(self) -> GuardClient | None:
        """The way to write to one player alone. Only PalDefender has one."""
        objGuard = self.guard_on_duty()
        return objGuard.client() if objGuard is not None and objGuard.line_open() else None

    def tell(self, objPlayer: Player, strText: str) -> None:
        """Writes to one player alone when that is possible, otherwise everybody sees it."""
        objLine = self.private_line()
        if objLine is None:
            self.say(" / ".join(strText.splitlines())[:MESSAGE_LIMIT])
            return
        for strLine in strText.splitlines()[:8]:
            objLine.whisper(objPlayer.strUserId, strLine[:MESSAGE_LIMIT])

    def save_world(self) -> None:
        """Asks the server to save the world."""
        self.client().save()

    def kick(self, objPlayer: Player, strMessage: str = "") -> None:
        """Removes a player, who may come back."""
        self.client().kick(objPlayer.strUserId, strMessage)
        self.announce_event(Kind.PLAYER_MODERATED, f"{objPlayer.strName} was kicked", strMessage)

    def ban(self, objPlayer: Player, strMessage: str = "", dblHours: float = 0) -> None:
        """Bans a player, for a number of hours or for good when that is 0."""
        self.ban_id(objPlayer.strUserId, strMessage, dblHours, strName=objPlayer.strName)

    def ban_id(self, strUserId: str, strMessage: str = "", dblHours: float = 0, *, strName: str = "") -> None:
        """Works for people who are offline too. With hours, the ban is lifted by itself."""
        self.client().ban(strUserId, strMessage)
        if dblHours:
            self.settings.dicTimedBans[strUserId] = time.time() + dblHours * 3600
            self.objStore.save()
        elif self.settings.dicTimedBans.pop(strUserId, None) is not None:
            self.objStore.save()
        strDetail = f"For {text.duration(dblHours * 3600)}. {strMessage}".strip() if dblHours else strMessage
        self.announce_event(Kind.PLAYER_MODERATED, f"{strName or strUserId} was banned", strDetail)

    def run_command(self, strCommand: str) -> str:
        """A typed console command. The server must have RCON turned on."""
        objWorld = self._need()[2]
        dicValues = objWorld.raw(blnIncludeWaiting=False)
        if dicValues.get("RCONEnabled", "").strip().lower() != "true":
            raise RconError("Typed commands need RCON. Turn it on in World settings, then restart the server.")
        if (mchUnban := re.match(r"\s*/?unban\w*\s+(\S+)", strCommand, re.IGNORECASE)) is not None:
            ownwork.removed(f"ban:{mchUnban[1]}")
        # Only the first word: what follows can be a password.
        self.announce_event(Kind.COMMAND, f"Command {strCommand.split(maxsplit=1)[0] if strCommand.split() else ''}")
        return rcon.run(
            int(float(dicValues.get("RCONPort", "25575"))),
            objWorld.connection().strPassword,
            strCommand,
            blnBase64=self.objGuard is not None and self.objGuard.installed and self.objGuard.value("RCONbase64"),
        )

    def unban(self, strUserId: str) -> None:
        """Removes a ban."""
        ownwork.removed(f"ban:{strUserId}")
        self.client().unban(strUserId)
        if self.settings.dicTimedBans.pop(strUserId, None) is not None:
            self.objStore.save()
        self.announce_event(Kind.PLAYER_MODERATED, "Ban removed", strUserId)

    def banned(self) -> list[str]:
        """The players in the server's own ban list. After the ID, the server writes its own number for the player."""
        if self.objLayout is None:
            return []
        try:
            lstLines = self.objLayout.ban_list.read_text(encoding="utf-8-sig", errors="replace").splitlines()
        except OSError:
            return []
        return [strId for strLine in lstLines if (strId := strLine.partition(",")[0].strip())]

    def uptime_started(self) -> datetime | None:
        """The moment the server started."""
        dblStarted = self.objSnapshot.dblStartedAt
        return datetime.fromtimestamp(dblStarted) if dblStarted else None
