"""What several jobs have in common: ending the server, starting it again, and a backup in between."""

from __future__ import annotations

import contextlib
import logging
import socket
import time
from collections.abc import Collection, Iterator, Mapping
from pathlib import Path
from typing import TYPE_CHECKING

from .. import away, backup, text
from ..backup import Backup, BackupError
from ..catalog import BY_KEY
from ..events import Kind, Level
from ..process import LaunchError
from ..rest import RestClient, RestError
from ..schedule import warning_marks
from ..tasks import Task
from ..worldconfig import WorldConfig
from .runtimejobs import RuntimeJobs
from .states import State

if TYPE_CHECKING:
    pass

logApp = logging.getLogger(__name__)


class Steps(RuntimeJobs):
    """What several jobs have in common: ending the server, starting it again, and a backup in between."""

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
        self._check_hold()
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
        self._need_runtime(objTask, self.objLayout)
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
                    objClient.shutdown(1, self.told(strMessage))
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
                objClient.announce(self.told(f"{strMessage} in {text.duration(intMark)}"))
        while (dblLeft := dblDeadline - time.monotonic()) > 0:
            objTask.update(f"{strMessage} in {text.duration(dblLeft)}")
            objTask.sleep(min(1.0, dblLeft))

    def _save_now(self, objTask: Task) -> None:
        """Lets a running server write its world to the disk."""
        with contextlib.suppress(RestError):
            objTask.update("Saving the world")
            self.client().save()
            objTask.sleep(1)

    def _backup(self, objTask: Task, strReason: str) -> Backup:
        """Makes a backup, tidies old ones and copies it to the second folder."""
        objLayout, objProcess, _ = self._need()
        if objProcess.running():
            self._save_now(objTask)
        objMade = backup.create(objLayout, self.backup_folder, strReason, objTask)
        objOptions = self.settings.objBackup
        backup.tidy(self.backup_folder, objOptions)
        self.objAllowance.tidy()
        if strElsewhere := objOptions.strCopyTo.strip():
            objTask.update("Copying the backup to the second folder")
            try:
                backup.copy_elsewhere(objMade, Path(strElsewhere))
                backup.tidy(Path(strElsewhere), objOptions)
            except (OSError, BackupError) as excError:
                self.announce_event(Kind.BACKUP_FAILED, "Second copy failed", str(excError), Level.WARNING)
        self.announce_event(Kind.BACKUP_DONE, "Backup finished", text.size(objMade.intSize), Level.GOOD)
        if objOptions.strAway:
            self.background(self.send_away, "away", blnHeavy=True)
        return objMade

    def send_away(self) -> None:
        """Takes the new backups to the place on the internet. Two at once would send the same file twice."""
        with self._lckAway:
            try:
                if objPlace := away.place_of(self):
                    lstHere = backup.list_backups(self.backup_folder)
                    away.send_new(objPlace, lstHere, self.settings.objBackup.intAwayKeep, Task("Copy on the internet"))
            except (OSError, BackupError) as excError:
                self.announce_event(Kind.BACKUP_FAILED, "The copy on the internet failed", str(excError), Level.WARNING)

    def _backup_or_warn(self, objTask: Task, strReason: str) -> None:
        """A failed backup is reported but never leaves the server down."""
        try:
            self._backup(objTask, strReason)
        except (BackupError, OSError) as excError:
            self.announce_event(Kind.BACKUP_FAILED, "Backup failed", str(excError), Level.ERROR)
