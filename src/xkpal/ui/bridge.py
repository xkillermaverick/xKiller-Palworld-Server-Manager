"""Carries engine news to the window and slow calls away from it."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any

from PySide6.QtCore import QObject, QRunnable, QThreadPool, QTimer, Signal, Slot

from ..core.engine import PROBLEMS, Busy, Engine, LogLine, SettingsChanged, Snapshot
from ..core.events import Event

log = logging.getLogger(__name__)


class _Job(QRunnable):
    def __init__(self, work: Callable[[], Any], done: Callable[[Any, str], None]) -> None:
        super().__init__()
        self.work = work
        self.done = done

    def run(self) -> None:
        result, problem = None, ""
        try:
            result = self.work()
        except (Busy, *PROBLEMS, RuntimeError) as error:
            problem = str(error) or type(error).__name__
        except Exception as error:
            log.exception("A window action failed")
            problem = f"Unexpected problem: {error}"
        self.done(result, problem)


class Bridge(QObject):
    snapshot = Signal(object)
    event = Signal(object)
    settings = Signal()
    line = Signal(str)
    notice = Signal(str, str)
    _finished = Signal(object, object, str)

    def __init__(self, engine: Engine) -> None:
        super().__init__()
        self.engine = engine
        self._pool = QThreadPool(self)
        self._pool.setMaxThreadCount(4)
        self._pool.setExpiryTimeout(15000)
        self._finished.connect(self._deliver)
        self._saving = QTimer(self, singleShot=True, interval=500)
        self._saving.timeout.connect(self._save)
        self._unsubscribe = engine.bus.subscribe(self._heard)

    def _heard(self, message: object) -> None:
        """Runs in the engine's threads. Signals move the message to the window's thread."""
        if isinstance(message, Snapshot):
            self.snapshot.emit(message)
        elif isinstance(message, Event):
            self.event.emit(message)
        elif isinstance(message, SettingsChanged):
            self.settings.emit()
        elif isinstance(message, LogLine):
            self.line.emit(message.text)

    def run(
        self,
        work: Callable[[], Any],
        done: Callable[[Any], None] | None = None,
        *,
        said: str = "",
        ended: Callable[[], None] | None = None,
    ) -> None:
        """Do slow work off the window's thread, then hand the result back to it. ``ended`` runs even if it failed."""

        def after(result: Any, problem: str) -> None:
            if problem:
                self.notice.emit(problem, "bad")
            if ended is not None:
                ended()
            if problem:
                return
            if said:
                self.notice.emit(said, "good")
            if done is not None:
                done(result)

        self._pool.start(_Job(work, lambda result, problem: self._finished.emit(after, result, problem)))

    @Slot(object, object, str)
    def _deliver(self, after: Callable[[Any, str], None], result: Any, problem: str) -> None:
        try:
            after(result, problem)
        except RuntimeError:
            # The page that asked was closed while the work ran.
            log.debug("A result arrived after its page closed")

    def attempt(self, work: Callable[[], Any]) -> bool:
        """For quick calls that only start a job. Shows the reason when it cannot start."""
        try:
            work()
        except (Busy, *PROBLEMS, RuntimeError) as error:
            self.notice.emit(str(error), "bad")
            return False
        return True

    def save_soon(self) -> None:
        self._saving.start()

    def _save(self) -> None:
        self.attempt(self.engine.save_settings)

    def close(self) -> None:
        if self._saving.isActive():
            self._saving.stop()
            self._save()
        self._unsubscribe()
        self._pool.clear()
        self._pool.waitForDone(3000)
