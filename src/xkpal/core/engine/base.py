"""What every part of the engine builds on: the settings, the records and the way to the server."""

from __future__ import annotations

import contextlib
import functools
import logging
import re
import threading
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .. import account, download, eventlook, ini, language, themefile, versions, ways
from ..addons import Addons
from ..allowance import Allowance
from ..ampsettings import AmpSettings
from ..commercial import License
from ..door import Door
from ..eventfile import EventFile
from ..events import EventBus, History, Kind, Level
from ..features import FeatureHost
from ..greetings import Greetings
from ..guard import Guard
from ..heldback import HeldFiles
from ..layout import ServerLayout, carry_settings
from ..metrics import MetricHistory
from ..modstore.keeper import Keeper
from ..needs import NeedLog
from ..online import OnlineLog
from ..paths import AppPaths
from ..process import LaunchError, ServerProcess
from ..reminder import Reminder
from ..rest import RestClient, RestError, ServerInfo
from ..rightsfix import FileCare
from ..seasons import SeasonLog
from ..secrets import SecretStore
from ..settings import SettingsStore, WaySettings
from ..steamcmd import SteamCmd
from ..tasks import Task
from ..transfers import Transfers
from ..tuning import NORMAL, EngineConfig, SpeedLog
from ..usage import Usage
from ..versions import VersionLog
from ..ways.panels import Amp
from ..website import Website
from ..worldconfig import WorldConfig
from .states import Busy, Ended, Held, SettingsChanged, Snapshot, State

if TYPE_CHECKING:
    from ..layers import Layers
    from ..service.deputy import Deputy
    from ..worlds.editing import Editing
    from ..worlds.links import Links
    from ..worlds.tools import WorldTools

logApp = logging.getLogger(__name__)


class Base:
    """What every part of the engine builds on: the settings, the records and the way to the server."""

    def __init__(self, objPaths: AppPaths, *, dblPoll: float = 3.0) -> None:
        """Opens the settings and records of one profile. Nothing runs until start is called."""
        self.objPaths = objPaths.ensure()
        self.objStore = SettingsStore(objPaths.settings)
        self.objSecrets = SecretStore(objPaths.secrets)
        download.use_proxy(self.objSecrets.get("download_proxy"))
        self.objBus = EventBus()
        self.objHistory = History(objPaths.history)
        self.objEventFile = EventFile(
            objPaths.event_files,
            lambda: self.server_name,
            lambda: self.settings.objInterface.blnEventFile,
            lambda: self.event_design,
        )
        self.objMetrics = MetricHistory(objPaths.graph)
        self.objFeatures = FeatureHost(self)
        self.objWebsite = Website(self)
        self.objGreetings = Greetings(self)
        self.objUsage = Usage(self)
        self.objReminder = Reminder(self)
        self.objLicense = License(self)
        self.objDoor = Door(self)
        self.objAllowance = Allowance(self)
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
        self._lckAway = threading.Lock()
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
        self.objOnline = OnlineLog(objPaths.pthRoot / "online.json")
        self.objSeasons = SeasonLog(objPaths.pthRoot / "seasons.json")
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

    @property
    def event_design(self) -> dict[str, Any]:
        """How the text of the event log looks."""
        dicAll = self.event_designs
        return dicAll.get(self.settings.objInterface.strEventDesign) or next(iter(dicAll.values()))

    @property
    def event_designs(self) -> dict[str, dict[str, Any]]:
        """Every design there is: of the app, of the website for whoever is signed in, and from files of the user."""
        lstWebsite = eventlook.read(self.objWebsite.dicDesigns) if account.signed_in(self) else []  # type: ignore[arg-type]
        lstAll = [*eventlook.built_in(), *lstWebsite, *eventlook.own(self.objPaths.event_designs)]
        return {dicOne["id"]: dicOne for dicOne in lstAll}

    @property
    def website_themes(self) -> list[themefile.ThemeFile]:
        """The themes of the website's gallery, for whoever is signed in. "DLC" in the lists."""
        return themefile.gallery(self.objWebsite.varThemes) if account.signed_in(self) else []  # type: ignore[arg-type]

    @property
    def server_name(self) -> str:
        """What the server is called in its settings."""
        return (ini.unquote(self.objWorld.raw().get("ServerName", "")) if self.objWorld else "") or "Palworld server"

    @property
    def settings(self):
        """The user's settings."""
        return self.objStore.objValue

    @functools.cached_property
    def objWorlds(self) -> WorldTools:
        """The world tools. They are only loaded when somebody uses them."""
        from ..worlds.tools import WorldTools

        return WorldTools(self)

    @functools.cached_property
    def objEditing(self) -> Editing:
        """The save editor. It is only loaded when somebody uses it."""
        from ..worlds.editing import Editing

        return Editing(self)

    @property
    def unsaved_edits(self) -> int:
        """How many changes in the save editor are not in the world yet."""
        objSession = self.objEditing.objSession if "objEditing" in self.__dict__ else None
        return objSession.intChanges if objSession else 0

    @property
    def edit_mark(self) -> str:
        """Tells an open page whether somebody else changed something in the save editor. Empty without an open world."""
        return self.objEditing.mark if "objEditing" in self.__dict__ else ""

    @functools.cached_property
    def objLayers(self) -> Layers:
        """World settings that are borrowed for a while. Only loaded when a theme day or an event is on."""
        from ..layers import Layers

        return Layers(self)

    @functools.cached_property
    def objLinks(self) -> Links:
        """Players with more than one account. Also only loaded when there are some."""
        from ..worlds.links import Links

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
            self._join_amp()
            self.objTuning: EngineConfig | None = EngineConfig(self.objLayout, self.objPaths.pthRoot / "waiting-engine.json")
            self.objGuard: Guard | None = Guard(self.objLayout, self.objPaths.pthRoot / "waiting-paldefender.json")
            # The power can go while the version changes.
            with contextlib.suppress(OSError):
                if versions.put_right(self.objLayout):
                    logApp.warning("A change of the Palworld version was not finished, so it was undone")
        else:
            self.objLayout = self.objProcess = self.objWorld = self.objTuning = self.objGuard = self.objAmp = None

    def _join_amp(self) -> None:
        """Lets AMP hear of every change, when it is AMP that runs the server."""
        self.objAmp: AmpSettings | None = None
        objKeeper = getattr(self.objProcess, "objKeeper", None)
        if isinstance(objKeeper, Amp) and self.objWorld is not None:
            self.objAmp = AmpSettings(self.objPaths.pthRoot / "waiting-amp.json", objKeeper)
            self.objWorld.fncChanged = self.objAmp.note
            objKeeper.fncBefore = self.tell_amp

    def tell_amp(self) -> None:
        """Gives AMP the changes that wait for it. They go on waiting when it does not take them."""
        if self.objAmp is None:
            return
        try:
            lstMissing = self.objAmp.send()
        except ways.WayError as excError:
            self.announce_event(
                Kind.NOTE, "AMP does not have the newest settings yet", f"{excError} They are sent again.", Level.WARNING
            )
            return
        if lstMissing:
            strNames = ", ".join(lstMissing)
            self.announce_event(Kind.NOTE, "AMP has no place for some settings", f"Change them in AMP: {strNames}.")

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

    def told(self, strText: str) -> str:
        """A text of the app in the language for Discord, phones and the game. What people wrote themselves stays."""
        objOptions = self.settings.objInterface
        strCode = objOptions.strLanguage if objOptions.strTold == "app" else objOptions.strTold
        return language.told(strText, strCode, self.objPaths.languages)

    def save_settings(self) -> None:
        """Saves the settings and lets every part know they changed."""
        lstChanges = self.objStore.changes()
        self.objStore.save()
        for strTitle, strDetail in lstChanges:
            self.announce_event(Kind.SETTING, strTitle, strDetail)
        download.use_proxy(self.objSecrets.get("download_proxy"))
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

    def wake(self) -> None:
        """Makes the background loop look now instead of in a few seconds."""
        self._objWake.set()

    def _check_hold(self) -> None:
        """Stops here while the server is paused."""
        if strWhy := self.settings.objServer.strHeld:
            raise Held(f"This server is paused. {strWhy}")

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
