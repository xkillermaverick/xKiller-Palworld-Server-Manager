"""Works out why the server crashed and tells it in plain words. How it thinks is in ``core/detective``."""

from __future__ import annotations

import shutil
import threading
import time
from pathlib import Path

import psutil

from .. import addons, text
from ..detective import Case, Casebook, CrashFound, Facts, Note
from ..detective.gameside import read_loader, read_log, read_report, reports
from ..detective.setup import Setup, changes, look
from ..detective.systemside import read_system, why_down
from ..detective.verdict import judge
from ..detective.windowside import message
from ..engine import Engine, Link
from ..events import Kind, Level
from ..features import BaseRuntime
from ..files import from_row, read_json, to_row, write_json
from ..layout import WINDOWS

# After this long the server counts as running well with everything it has now.
WELL = 10 * 60
# A server that did not answer for this long since its start does not get ready any more. Big worlds need a while.
STUCK = 8 * 60
# How often the screen is asked for an error window while the server does not answer.
_GLANCE = 10.0
# Palworld writes its report beside the crash, and Windows its own a moment later.
_PATIENCE = 12.0
_WEEK = 7 * 86400


class CrashDetective(BaseRuntime):
    """Looks into every crash and keeps what it found."""

    def __init__(self, objEngine: Engine) -> None:
        """Reads what it found before."""
        super().__init__(objEngine)
        self.objBook = Casebook(objEngine.objPaths.crashes)
        self._pthWell = objEngine.objPaths.last_good
        self._objWell = self._read_well()
        self._objNow: Setup | None = None
        self._dblNowFor = 0.0
        self._blnWellFor = False
        # The start of the server that answered already, or was told about because it never did.
        self._dblAnswered = 0.0
        # The start that ended at an error window, and when the screen was looked at last.
        self._dblWindowFor = 0.0
        self._dblGlanced = 0.0
        self._pthUp = objEngine.objPaths.server_up
        self._dblTouched = 0.0
        self._objStop = threading.Event()

    def _read_well(self) -> Setup | None:
        """How everything was when the server last ran well."""
        try:
            return from_row(Setup, read_json(self._pthWell))
        except TypeError:
            return None

    def start(self) -> None:
        """The first time, it learns from the crashes that Palworld wrote down before."""
        if not self.objEngine.objPaths.crashes.exists():
            self.objEngine.background(self._read_old, "old-crashes")
        try:
            dblSeen = self._pthUp.stat().st_mtime
            dblStarted = float((read_json(self._pthUp) or {}).get("started") or 0)
            self._pthUp.unlink()
        except (OSError, AttributeError, ValueError):
            return
        if dblSeen < psutil.boot_time():
            self.objEngine.background(lambda: self._after_restart(dblSeen, dblStarted), "after-restart")

    def stop(self) -> None:
        """Ends the waiting."""
        self._objStop.set()

    def tick(self, dblNow: float) -> None:
        """Remembers what the server was started with, and later that it ran well with it."""
        dblStarted = self.objEngine.objSnapshot.dblStartedAt
        if not dblStarted:
            if self._dblTouched:
                self._dblTouched = 0.0
                self._pthUp.unlink(missing_ok=True)
            return
        if dblNow - self._dblTouched > 60:
            self._dblTouched = dblNow
            write_json(self._pthUp, {"started": dblStarted})
        if self._dblNowFor != dblStarted:
            self._dblNowFor, self._blnWellFor = dblStarted, False
            self._objNow = self._look()
        self._watch_window(dblNow, dblStarted)
        self._watch_start(dblNow, dblStarted)
        if not self._blnWellFor and self._objNow is not None and dblNow - dblStarted > WELL:
            self._blnWellFor, self._objWell = True, self._objNow
            write_json(self._pthWell, to_row(self._objNow))

    def _watch_window(self, dblNow: float, dblStarted: float) -> None:
        """Tells about a server that waits at an error window, whether it answered before or not."""
        if (
            self._dblWindowFor == dblStarted
            or self.objEngine.objSnapshot.enmLink is not Link.WAITING
            or dblNow - self._dblGlanced < _GLANCE
        ):
            return
        self._dblGlanced = dblNow
        objProcess = self.objEngine.objProcess
        strSaid = message(objProcess.find()) if objProcess is not None else ""
        if strSaid:
            # That it does not answer is explained with this.
            self._dblWindowFor = self._dblAnswered = dblStarted
            self._begin(None, dblStarted, Note("A window of the server", strSaid, "window"), strMessage=strSaid)

    def _watch_start(self, dblNow: float, dblStarted: float) -> None:
        """Tells about a server that runs but never gets ready. A mod that does not fit often ends like this."""
        if self._dblAnswered == dblStarted:
            return
        blnWaiting = self.objEngine.objSnapshot.enmLink is Link.WAITING
        if blnWaiting and dblNow - dblStarted < STUCK:
            return
        self._dblAnswered = dblStarted
        if blnWaiting:
            strWords = f"It has been running for {text.duration(dblNow - dblStarted)} and never answered."
            self._begin(None, dblStarted, Note("This app", strWords, "stuck"))

    def _look(self) -> Setup | None:
        """What the server consists of now."""
        objEngine = self.objEngine
        if objEngine.objLayout is None:
            return None
        dicVersions = {
            objAddon.strName: objEngine.objAddons.version(objAddon, objEngine.objLayout) for objAddon in addons.ALL
        }
        return look(objEngine.shown_mods(), objEngine.objLayout.installed_build(), objEngine.objWorld, dicVersions)

    def server_crashed(self, intCode: int | None, dblStarted: float) -> None:
        """The engine calls this at once."""
        self._begin(intCode, dblStarted)

    def _begin(self, intCode: int | None, dblStarted: float, *tupNotes: Note, strMessage: str = "") -> None:
        """Reads now what the next start would wipe away, and the rest beside it."""
        objEngine = self.objEngine
        objLayout, objProcess = objEngine.objLayout, objEngine.objProcess
        if objLayout is None or objProcess is None:
            return
        objFacts = Facts(
            dblAt=time.time(),
            dblStarted=dblStarted,
            intCode=intCode,
            blnWindows=WINDOWS,
            intMemory=objEngine.objSnapshot.intMemory,
            intTotalMemory=psutil.virtual_memory().total,
            lstNotes=list(tupNotes),
            strMessage=strMessage,
        )
        # A crash in the first seconds comes before the engine's next look, so nothing was remembered yet.
        objNow = self._objNow if self._dblNowFor == dblStarted else self._look()
        if objNow is not None:
            objFacts.lstMods = list(objNow.dicMods)
            if self._objWell is not None:
                objFacts.lstChanges = changes(self._objWell, objNow)
        read_loader(objFacts, objLayout)
        pthLog = objProcess.pthLogFile
        objEngine.background(lambda: self._investigate(objFacts, pthLog), "crash-detective")

    def _investigate(self, objFacts: Facts, pthLog: Path | None) -> None:
        """Collects the rest, decides and tells it."""
        objLayout = self.objEngine.objLayout
        if objLayout is None:
            return
        dblSince = objFacts.dblAt - 90
        # A report from an earlier crash has to stay out of this one.
        if objFacts.dblStarted:
            dblSince = max(dblSince, objFacts.dblStarted)
        dblEnd = time.monotonic() + _PATIENCE
        blnStuck = any(objNote.strMark in ("stuck", "window") for objNote in objFacts.lstNotes)
        lstReports = reports(objLayout, dblSince)
        while not lstReports and not blnStuck and time.monotonic() < dblEnd:
            if self._objStop.wait(1):
                break
            lstReports = reports(objLayout, dblSince)
        if lstReports:
            # Its last lines are written after the file appears.
            self._objStop.wait(1)
            read_report(objFacts, lstReports[-1][1])
        read_log(objFacts, pthLog)
        read_system(objFacts, dblSince)
        try:
            objFacts.intFreeDisk = shutil.disk_usage(objLayout.pthRoot).free
        except OSError:
            objFacts.intFreeDisk = -1
        self._close(judge(objFacts))

    def _after_restart(self, dblSeen: float, dblStarted: float) -> None:
        """The server was running when the computer went down. Finds out why, and says nothing when people did it."""
        strMark = why_down(int(time.time() - psutil.boot_time()) + 300)
        if strMark:
            objFacts = Facts(dblAt=dblSeen, dblStarted=dblStarted, blnWindows=WINDOWS)
            strWords = f"The computer started again {text.when(psutil.boot_time(), blnInside=True)}."
            objFacts.lstNotes.append(Note("This computer", strWords, strMark))
            self._close(judge(objFacts))

    def _close(self, objCase: Case) -> None:
        """Keeps the answer and tells it."""
        self.objBook.add(objCase)
        intTimes = self.objBook.again(objCase.strMark, objCase.dblAt - _WEEK)
        strWords = objCase.strWhy
        if intTimes > 1:
            strWords += f" The same crash happened {intTimes} times in the last 7 days."
        if objCase.lstSteps:
            strWords += f" What helps: {objCase.lstSteps[0][0]}"
        self.objEngine.announce_event(Kind.CRASH_REASON, objCase.strTitle, strWords, Level.WARNING)
        self.objEngine.objBus.publish(CrashFound(objCase.strId))

    def _read_old(self) -> None:
        """Explains the crashes from before this was turned on, as far as their reports tell."""
        objLayout = self.objEngine.objLayout
        if objLayout is None:
            return
        for dblAt, pthReport in reports(objLayout)[-10:]:
            objFacts = Facts(dblAt=dblAt, blnWindows=WINDOWS, intTotalMemory=psutil.virtual_memory().total)
            read_report(objFacts, pthReport)
            self.objBook.add(judge(objFacts))
        self.objEngine.objBus.publish(CrashFound(""))

    def cases(self) -> list[Case]:
        """Everything it found, the newest first."""
        return self.objBook.all()

    def times(self, objCase: Case) -> int:
        """How often the same crash happened in the week before it, counting itself."""
        return self.objBook.again(objCase.strMark, objCase.dblAt - _WEEK)


def create(objEngine: Engine) -> CrashDetective:
    """Makes this feature for the engine."""
    return CrashDetective(objEngine)
