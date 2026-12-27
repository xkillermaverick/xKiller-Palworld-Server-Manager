"""The protection watch: tells the owner what looks like an attack or a break-in. It never does anything about it."""

from __future__ import annotations

import logging
import threading

import psutil

from ... import __version__
from .. import addons, bundle, mods, text
from ..addons import SAVE_TOOLS
from ..engine import Engine, Link, State
from ..events import Kind, Level
from ..features import BaseRuntime
from ..logs import LogTail
from ..modstore import placing
from ..paths import finished_folder, is_finished
from ..settings import WatchSettings
from ..watching import gates, looks, packets, programs
from ..watching.belongings import Belongings, Doubt
from ..watching.programs import CHANGED, GONE, Change, Programs

logApp = logging.getLogger(__name__)

EVERY = 15.0
# Settings, world, backups and the app's own files change rarely, so they are looked at less often.
MINUTE = 60.0
HOUR, DAY = 3600.0, 86400.0
# A stranger who only looks comes back once or twice. This many times as often as wrong passwords is trying.
KNOCKS = 3
FEATURE = "protection_watch"
_HARMLESS = "If that was you, say so on the Protection page."


def app_programs(objEngine: Engine) -> Programs:
    """The list of this app's own program files. Only the finished program has one."""
    return Programs(objEngine.objPaths.watched_app, programs.APP_ENDINGS, {"data", "__pycache__"})


class ProtectionWatch(BaseRuntime):
    """Looks every few seconds, in the background. Traffic only while the server runs, everything else always."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without having seen anything."""
        super().__init__(objEngine)
        self.objPrograms = Programs(objEngine.objPaths.watched)
        self.objAppPrograms = app_programs(objEngine)
        self.objBelongings = Belongings(objEngine.objPaths.belongings)
        self._objGates = gates.Gates()
        self._objPackets = packets.Packets()
        self._objTail = LogTail()
        self._blnTailReady = False
        self._lckWork = threading.Lock()
        self._dblLooked = 0.0
        # When everything was told last, so that the same thing is not told again and again.
        self._dicTold: dict[str, float] = {}
        self._intFloods = 0
        # Programs the server started that nobody said anything about yet.
        self.lstStarted: list[str] = []
        # Which start of the server the files were looked at for, and when.
        self._dblStart = 0.0
        self._dblFiles = 0.0
        self._dblBelongings = -MINUTE
        # Never means that the app's own files are read as a whole.
        self._dblApp: float | None = None

    @property
    def _choice(self) -> WatchSettings:
        """What the user wants to know about."""
        return self.objEngine.settings.objWatch

    def tick(self, dblNow: float) -> None:
        """Begins a look when it is time and the last one has ended."""
        if dblNow - self._dblLooked < EVERY:
            return
        self._dblLooked = dblNow
        if self._lckWork.acquire(blocking=False):
            self.objEngine.background(lambda: self._look(dblNow), "protection watch", blnHeavy=True)

    def _look(self, dblNow: float) -> None:
        """One look at everything. What fails is written to the log and tried again next time."""
        try:
            self._belongings(dblNow)
            self._app(dblNow)
            if self.objEngine.objSnapshot.enmState is not State.RUNNING:
                return
            self._guesses(dblNow)
            self._gates(dblNow)
            if self._choice.blnFloods:
                self._flood(dblNow)
            if self._choice.blnStarted:
                self._started(dblNow)
            self._files(dblNow)
        except (OSError, psutil.Error, ValueError):
            logApp.warning("The protection watch could not look", exc_info=True)
        finally:
            self._lckWork.release()

    def _tell(self, strKey: str, dblPause: float, dblNow: float, strTitle: str, strDetail: str) -> None:
        """Tells something, unless it was told a short while ago."""
        if dblNow - self._dicTold.get(strKey, -DAY) >= dblPause:
            self._dicTold = {strOld: dblAt for strOld, dblAt in self._dicTold.items() if dblNow - dblAt < DAY}
            self._dicTold[strKey] = dblNow
            self.objEngine.announce_event(Kind.WATCH, strTitle, strDetail, Level.WARNING)

    def stop(self) -> None:
        """One last look, so that nothing is missed between now and the next time. Turned off, everything is forgotten."""
        if not self.objEngine.settings.dicFeatures.get(FEATURE):
            self.objBelongings.forget()
        elif self._lckWork.acquire(timeout=2):
            try:
                self._belongings(self._dblBelongings + MINUTE)
            except (OSError, ValueError):
                logApp.warning("The protection watch could not take its last look", exc_info=True)
            finally:
                self._lckWork.release()

    # What belongs to the server and to this app

    def parts(self) -> set[str]:
        """What is looked at now, by the names in looks.py. On another computer there are no files to look at."""
        objChoice, blnHere = self._choice, not self.objEngine.distant and self.objEngine.objLayout is not None
        # In a container the settings come from outside and are written again at every start.
        blnContainer = self.objEngine.settings.objServer.objWay.strWay == "container"
        dicWanted = {
            looks.SETTINGS: objChoice.blnSettings and blnHere and not blnContainer,
            looks.BANS: objChoice.blnSettings and blnHere,
            looks.WORLD: objChoice.blnWorld and blnHere,
            looks.BACKUPS: objChoice.blnBackups,
            looks.OWN: objChoice.blnApp,
            looks.PLUGINS: objChoice.blnApp,
        }
        return {strPart for strPart, blnWanted in dicWanted.items() if blnWanted}

    def _belongings(self, dblNow: float) -> None:
        """Looks at settings, world, backups and the app's own files, unless a job is changing them right now."""
        if dblNow - self._dblBelongings < MINUTE or self.objEngine.busy:
            return
        self._dblBelongings = dblNow
        blnRunning = self.objEngine.objSnapshot.enmState is not State.STOPPED
        self._tell_doubts(self.objBelongings.look(self.objEngine, self.parts(), blnRunning=blnRunning))

    def _tell_doubts(self, lstDoubts: list[Doubt]) -> None:
        """One message for everything that was found together."""
        if len(lstDoubts) == 1:
            self.objEngine.announce_event(Kind.WATCH, lstDoubts[0].strTitle, lstDoubts[0].strWords, Level.WARNING)
        elif lstDoubts:
            strAll = ". ".join(objDoubt.strTitle for objDoubt in lstDoubts[:4]) + ("…" if len(lstDoubts) > 4 else ".")
            strTitle = f"{len(lstDoubts)} things were changed outside this app"
            self.objEngine.announce_event(Kind.WATCH, strTitle, strAll, Level.WARNING)

    def _app(self, dblNow: float) -> None:
        """Looks at the app's own program files: as a whole after it was opened, and quickly once an hour."""
        pthTop = finished_folder()
        blnThorough = self._dblApp is None
        if pthTop is None or not is_finished() or not self._choice.blnApp:
            return
        if self._dblApp is not None and dblNow - self._dblApp < HOUR:
            return
        self._dblApp = dblNow
        # A new version or newer packages explain that files are others.
        strBuild = f"{__version__} {bundle.running()}"
        lstChanges = self.objAppPrograms.look(pthTop, strBuild, {}, blnThorough=blnThorough)
        if lstChanges:
            strFiles = ", ".join(objChange.strFile for objChange in lstChanges[:4]) + ("…" if len(lstChanges) > 4 else "")
            strTitle = f"{text.count(len(lstChanges), 'file')} of this app changed"
            strWords = f"{strFiles}. No update did that. Install the app again from its download page if it was not you."
            self.objEngine.announce_event(Kind.WATCH, strTitle, strWords, Level.WARNING)

    # The control ports

    def _guesses(self, dblNow: float) -> None:
        """Reads in the server's log how often somebody gave a wrong password. Only Linux servers write that down."""
        objProcess = self.objEngine.objProcess
        if objProcess is None:
            return
        blnFresh, lstLines = self._objTail.read(objProcess.pthLogFile)
        # The first look only learns where the log ends, and this app's own wrong password is no attack.
        if (blnFresh and not self._blnTailReady) or self.objEngine.objSnapshot.enmLink is Link.REFUSED:
            self._blnTailReady = True
            self._objGates.forget_wrong()
            return
        self._blnTailReady = True
        self._objGates.read(lstLines, dblNow)
        intWrong = self._objGates.wrong(dblNow)
        if self._choice.blnGuesses and intWrong >= self._choice.intWrong:
            self._objGates.forget_wrong()
            self._tell(
                "wrong",
                HOUR,
                dblNow,
                "Somebody may be guessing your admin password",
                f"The server refused {intWrong} wrong passwords in 5 minutes. A program of yours with an old password does the "
                "same. If you do not know it, close the REST port in your router and use a long password.",
            )

    def _gates(self, dblNow: float) -> None:
        """Looks at who is connected to the control ports."""
        objWorld, objProcess = self.objEngine.objWorld, self.objEngine.objProcess
        if objWorld is None or objProcess is None:
            return
        dicValues = objWorld.raw(blnIncludeWaiting=False)
        dicPorts = {
            int(dicValues[strPort]): strName
            for strPort, strSwitch, strName in (
                ("RESTAPIPort", "RESTAPIEnabled", "REST"),
                ("RCONPort", "RCONEnabled", "RCON"),
            )
            if dicValues.get(strSwitch, "").strip().lower() == "true" and dicValues.get(strPort, "").strip().isdecimal()
        }
        self._objGates.note(gates.visits(objProcess.find(), dicPorts) if dicPorts else [], dblNow)
        objChoice = self._choice
        for strAddress in self._objGates.strangers(objChoice.lstKnown):
            objVisitor = self._objGates.dicVisitors[strAddress]
            strPort = ", ".join(sorted({f"{dicPorts[intPort]} port {intPort}" for intPort, _ in objVisitor.dicSeen}))
            intTimes = len(objVisitor.dicSeen)
            if objChoice.blnGuesses and intTimes >= objChoice.intWrong * KNOCKS:
                self._tell(
                    f"guess:{strAddress}",
                    HOUR,
                    dblNow,
                    f"{strAddress} keeps knocking on your server's {strPort}",
                    f"{intTimes} connections in 5 minutes. That is what guessing the admin password looks like. "
                    "Close the port in your router, unless you know the address.",
                )
            elif objChoice.blnStrangers and self._few_strangers(dblNow):
                self._tell(
                    f"stranger:{strAddress}",
                    DAY,
                    dblNow,
                    f"{strAddress} reached your server's {strPort} from the internet",
                    "Without the admin password nobody gets further, but nobody should come this far. Close the port in your "
                    "router. If the address is yours, add it to the known ones.",
                )
            if objChoice.blnFloods and objVisitor.intOpen >= objChoice.intLinks:
                self._tell(
                    f"links:{strAddress}",
                    HOUR,
                    dblNow,
                    f"{strAddress} holds {objVisitor.intOpen} connections open",
                    f"They go to your server's {strPort}. This can block the app and other programs from reaching it.",
                )

    def _few_strangers(self, dblNow: float) -> bool:
        """Says if there were only a few strangers in the last hour. Of a whole crowd one more line says enough."""
        intLately = sum(strKey.startswith("stranger:") and dblNow - dblAt < HOUR for strKey, dblAt in self._dicTold.items())
        if intLately < 3:
            return True
        self._tell(
            "crowd",
            6 * HOUR,
            dblNow,
            "Many strangers reach your server's control ports",
            "Programs that search the internet for open ports have found it. Close the REST and RCON ports in your router.",
        )
        return False

    # Floods

    def _flood(self, dblNow: float) -> None:
        """Tells when far more arrives than the players send, at two looks in a row."""
        objSnapshot = self.objEngine.objSnapshot
        objRate = self._objPackets.rate(packets.read(self.objEngine.settings.objServer.objLaunch.intPort), dblNow)
        if objRate is None:
            return
        intPlayers = objSnapshot.objMetrics.intPlayers if objSnapshot.objMetrics else 0
        intFps = objSnapshot.objMetrics.intFps if objSnapshot.objMetrics else 0
        self._intFloods = self._intFloods + 1 if objRate.flood(intPlayers, intFps) else 0
        if self._intFloods == 2:
            strLost = f", and {objRate.dblLost:,.0f} of them are thrown away" if objRate.dblLost > packets.LOST else ""
            self._tell(
                "flood",
                HOUR,
                dblNow,
                "More arrives at this computer than your players send",
                f"About {objRate.dblArrived:,.0f} packets each second{strLost}, with "
                f"{text.count(intPlayers, 'player')} online. This can be an attack, or a large download. If it goes on, ask "
                "your host or internet provider to filter it. This app cannot stop it.",
            )

    # The server's own folder

    def _started(self, dblNow: float) -> None:
        """Programs that the server started and that are not part of it."""
        objProcess = self.objEngine.objProcess
        prcServer = objProcess.find() if objProcess is not None else None
        # In Wine everything is started by something else.
        if prcServer is None or not prcServer.name().lower().startswith("palserver"):
            return
        lstAllowed = self.objPrograms.known().lstStarted
        lstNew = [strName for strName in programs.started(prcServer) if strName not in lstAllowed]
        # One that ended again stays on the page, because most of them run for a moment only.
        self.lstStarted = list(dict.fromkeys([*self.lstStarted, *lstNew]))
        for strName in lstNew:
            self._tell(
                f"started:{strName}",
                DAY,
                dblNow,
                f"The server started another program: {strName}",
                "The game does not do that by itself. A mod can, and so can somebody who broke in.",
            )

    def allow_start(self, strName: str) -> None:
        """The user says that the server may start this program."""
        self.objPrograms.allow_start(strName)
        self.lstStarted = [strOther for strOther in self.lstStarted if strOther != strName]

    def _files(self, dblNow: float) -> None:
        """Looks at the program files after each start of the server, and quickly once an hour."""
        objEngine, objLayout = self.objEngine, self.objEngine.objLayout
        dblStart = objEngine.objSnapshot.dblStartedAt or 0.0
        blnThorough = abs(dblStart - self._dblStart) > 30
        # An update in progress is not a break-in.
        if objLayout is None or objEngine.distant or objEngine.busy or objEngine.objSnapshot.enmLink is not Link.READY:
            return
        if not blnThorough and dblNow - self._dblFiles < HOUR:
            return
        self._dblStart, self._dblFiles = dblStart, dblNow
        if self._choice.blnPrograms:
            lstChanges = self.objPrograms.look(
                objLayout.pthRoot, objLayout.installed_build(), self.brought_by(), blnThorough=blnThorough
            )
            if lstChanges:
                self._tell_files(lstChanges, dblNow)
        if self._choice.blnMods:
            lstNames = sorted(
                objShown.strName
                for objShown in objEngine.shown_mods()
                if objShown.can_switch and objShown.objKept is None and objShown.tupMods[0].strKind != mods.OWN
            )
            if lstNew := self.objPrograms.new_mods(lstNames):
                self._tell(
                    f"mods:{','.join(lstNew)}",
                    0,
                    dblNow,
                    f"{text.count(len(lstNew), 'mod')} appeared that this app did not add",
                    f"{', '.join(lstNew[:8])}. If you put {'it' if len(lstNew) == 1 else 'them'} there yourself, all is well.",
                )

    def _tell_files(self, lstChanges: list[Change], dblNow: float) -> None:
        """One message for all files that changed together."""
        objFirst = lstChanges[0]
        strName = objFirst.strFile.rpartition("/")[2]
        if len(lstChanges) > 1:
            strTitle = f"{len(lstChanges)} program files of the server are not what they were"
        elif objFirst.strWhat == CHANGED:
            strTitle = f"{strName} was changed"
        elif objFirst.strWhat == GONE:
            strTitle = f"{strName} is gone"
        else:
            strTitle = f"{strName} is new in the server folder"
        strFiles = ", ".join(objChange.strFile for objChange in lstChanges[:4]) + ("…" if len(lstChanges) > 4 else "")
        self._tell(f"files:{dblNow}", 0, dblNow, strTitle, f"{strFiles}. Neither Steam nor this app did that. {_HARMLESS}")

    def brought_by(self) -> dict[str, str]:
        """Which add-on or mod brought each file, with its version. Everything else came from Steam."""
        objEngine, objLayout = self.objEngine, self.objEngine.objLayout
        if objLayout is None:
            return {}
        dicFrom: dict[str, str] = {}
        for objKept in objEngine.objMods.kept(objLayout):
            for strFile in objKept.lstFiles:
                pthFile = placing.as_it_is(objLayout.pthRoot / strFile)
                dicFrom[pthFile.relative_to(objLayout.pthRoot).as_posix()] = (
                    f"{objKept.strName} {objKept.strVersion} {objKept.dblAt}"
                )
        for objAddon in addons.ALL:
            if objAddon is SAVE_TOOLS:
                continue
            strVersion = objEngine.objAddons.version(objAddon, objLayout)
            for pthFile in objEngine.objAddons.files(objAddon) if strVersion else []:
                if pthFile.is_relative_to(objLayout.pthRoot):
                    dicFrom[pthFile.relative_to(objLayout.pthRoot).as_posix()] = f"{objAddon.strName} {strVersion}"
        return dicFrom


create = ProtectionWatch
