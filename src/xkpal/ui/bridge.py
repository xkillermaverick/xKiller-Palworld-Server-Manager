"""Carries engine news to the window and slow calls away from it."""

from __future__ import annotations

import contextlib
import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal, Slot

from ..core.detective import CrashFound
from ..core.engine import PROBLEMS, Busy, Engine, LogLine, SettingsChanged, Snapshot
from ..core.events import Event
from ..core.heldback import ScanChanged
from ..core.linked import ServersChanged
from ..core.logo import LogoChanged
from ..core.modstore import ArrivalChanged
from ..core.transfers import TransfersChanged
from ..core.whom import YOU, asked_by

logApp = logging.getLogger(__name__)


class _Job(QRunnable):
    """One piece of slow work for a spare thread."""

    def __init__(self, fncWork: Callable[[], Any], fncDone: Callable[[Any, str], None]) -> None:
        """Remembers what to do and whom to tell."""
        super().__init__()
        self.fncWork = fncWork
        self.sigDone = fncDone

    def run(self) -> None:
        """Does the work and passes on the result, or the problem in words."""
        varResult, strProblem = None, ""
        try:
            with asked_by(YOU):
                varResult = self.fncWork()
        except (Busy, *PROBLEMS, RuntimeError) as excError:
            strProblem = str(excError) or type(excError).__name__
        except Exception as excError:
            logApp.exception("A window action failed")
            strProblem = f"Unexpected problem: {excError}"
        # The app was closed while this was still working, so nobody is left to tell.
        with contextlib.suppress(RuntimeError):
            self.sigDone(varResult, strProblem)


class Bridge(QObject):
    """Stands between the window and the engine, so that slow work never freezes the window."""

    sigSnapshot = Signal(object)
    sigEvent = Signal(object)
    sigSettings = Signal()
    sigLogo = Signal()
    sigTransfers = Signal()
    sigScan = Signal()
    sigServers = Signal()
    sigMods = Signal()
    sigCrash = Signal(str)
    sigLine = Signal(str)
    sigNotice = Signal(str, str)
    _sigFinished = Signal(object, object, str)

    def __init__(self, objEngine: Engine) -> None:
        """Prepares up to four spare threads, which end after 15 seconds without work."""
        super().__init__()
        self.objEngine = objEngine
        self._objPool = QThreadPool(self)
        self._objPool.setMaxThreadCount(4)
        self._objPool.setExpiryTimeout(15000)
        self._sigFinished.connect(self._deliver)
        self._tmrSaving = QTimer(self, singleShot=True, interval=500)
        self._tmrSaving.timeout.connect(self._save)
        self._fncUnsubscribe = objEngine.objBus.subscribe(self._heard)

    def _heard(self, varMessage: object) -> None:
        """Runs in the engine's threads. Signals move the message to the window's thread."""
        if isinstance(varMessage, Snapshot):
            self.sigSnapshot.emit(varMessage)
        elif isinstance(varMessage, Event):
            self.sigEvent.emit(varMessage)
        elif isinstance(varMessage, SettingsChanged):
            self.sigSettings.emit()
        elif isinstance(varMessage, LogoChanged):
            self.sigLogo.emit()
        elif isinstance(varMessage, TransfersChanged):
            self.sigTransfers.emit()
        elif isinstance(varMessage, ScanChanged):
            self.sigScan.emit()
        elif isinstance(varMessage, ServersChanged):
            self.sigServers.emit()
        elif isinstance(varMessage, ArrivalChanged):
            self.sigMods.emit()
        elif isinstance(varMessage, CrashFound):
            self.sigCrash.emit(varMessage.strId)
        elif isinstance(varMessage, LogLine):
            self.sigLine.emit(varMessage.strText)

    def run(
        self,
        fncWork: Callable[[], Any],
        fncDone: Callable[[Any], None] | None = None,
        *,
        strSaid: str = "",
        fncEnded: Callable[[], None] | None = None,
    ) -> None:
        """Do slow work off the window's thread, then hand the result back to it. ``ended`` runs even if it failed."""

        def after(varResult: Any, strProblem: str) -> None:
            """Shows a problem, or gives the result to the page."""
            if strProblem:
                self.sigNotice.emit(strProblem, "bad")
            if fncEnded is not None:
                fncEnded()
            if strProblem:
                return
            if strSaid:
                self.sigNotice.emit(strSaid, "good")
            if fncDone is not None:
                fncDone(varResult)

        self._objPool.start(
            _Job(fncWork, lambda varResult, strProblem: self._sigFinished.emit(after, varResult, strProblem))
        )

    @Slot(object, object, str)
    def _deliver(self, fncAfter: Callable[[Any, str], None], varResult: Any, strProblem: str) -> None:
        """Gives a result to its page, unless the page is already gone."""
        try:
            fncAfter(varResult, strProblem)
        except RuntimeError:
            # The page that asked was closed while the work ran.
            logApp.debug("A result arrived after its page closed")

    def attempt(self, fncWork: Callable[[], Any]) -> bool:
        """For quick calls that only start a job. Shows the reason when it cannot start."""
        try:
            with asked_by(YOU):
                fncWork()
        except (Busy, *PROBLEMS, RuntimeError) as excError:
            self.sigNotice.emit(str(excError), "bad")
            return False
        return True

    def save_soon(self) -> None:
        """Saves the settings a moment from now, so that typing does not save at every key."""
        self._tmrSaving.start()

    def _save(self) -> None:
        """Saves the settings."""
        self.attempt(self.objEngine.save_settings)

    def close(self) -> None:
        """Saves what is not saved yet and ends the spare threads."""
        if self._tmrSaving.isActive():
            self._tmrSaving.stop()
            self._save()
        self._fncUnsubscribe()
        self._objPool.clear()
        self._objPool.waitForDone(3000)
