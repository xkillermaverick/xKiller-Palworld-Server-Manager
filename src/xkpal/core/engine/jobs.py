"""Runs one job at a time, tells what happens, and keeps small work out of the way."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import replace
from typing import TYPE_CHECKING

from .. import power, whom
from ..events import Event, Kind, Level
from ..tasks import Cancelled, Task
from .base import Base
from .states import PROBLEMS, Busy, Ended, Held, Snapshot, State, TaskView

if TYPE_CHECKING:
    pass

logApp = logging.getLogger(__name__)


class Jobs(Base):
    """Runs one job at a time, tells what happens, and keeps small work out of the way."""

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

    def announce_event(
        self, strKind: str, strTitle: str, strDetail: str = "", strLevel: str = Level.INFO, *, strPicture: str = ""
    ) -> None:
        """Records an event and sends it to everyone who listens."""
        objEvent = Event(strKind, strTitle, strDetail, strLevel, strBy=whom.who(), strPicture=strPicture)
        self.objHistory.add(objEvent)
        self.objEventFile.add(objEvent)
        self.objOnline.hear(objEvent)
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

    @property
    def busy(self) -> bool:
        """Says if a job is running."""
        return self._objTask is not None

    def _begin(
        self,
        strName: str,
        enmState: State | None,
        fncWork: Callable[[Task], None],
        *,
        blnCanCancel: bool = True,
        blnAlways: bool = False,
    ) -> Task:
        """Starts a job in the background. Only one can run at a time.

        A blocked install does only what is needed to leave with everything: stopping the server and backing up.
        """
        if self.objUsage.blocked and not blnAlways:
            raise Busy(self.objUsage.block)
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
            except (Held, *PROBLEMS) as excError:
                logApp.warning("%s failed", strName, exc_info=True)
                objTask.strProblem = str(excError) or "It did not finish."
                self._job_failed(strName, str(excError))
            except Exception as excError:
                logApp.exception("%s failed unexpectedly", strName)
                objTask.strProblem = "Something went wrong."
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

    def _forget_plans(self) -> None:
        """A deliberate stop also calls off any planned crash restart."""
        if (objCrash := self.objFeatures.get("crash_restart")) is not None:
            objCrash.cancel()
