"""Backups on a timer. Nothing is copied when the world has not changed."""

from __future__ import annotations

from .. import saves
from ..backup import list_backups
from ..engine import Busy, Engine
from ..features import BaseRuntime

RETRY = 600


class ScheduledBackups(BaseRuntime):
    """Backs up the world every so many minutes."""

    def __init__(self, objEngine: Engine) -> None:
        """Nothing is planned until the first look."""
        super().__init__(objEngine)
        self.dblDueAt: float | None = None
        self._dblLastTry = 0.0

    def _last_backup(self) -> float:
        """The moment of the newest backup, whoever asked for it."""
        lstBackups = list_backups(self.objEngine.backup_folder)
        return lstBackups[0].dblMadeAt if lstBackups else 0.0

    def tick(self, dblNow: float) -> None:
        """Makes a backup when it is time."""
        objEngine = self.objEngine
        objLayout = objEngine.objLayout
        dblRunning = objEngine.objSnapshot.dblStartedAt
        if objLayout is None or (objEngine.settings.objBackup.blnOnlyWhenRunning and dblRunning is None):
            self.dblDueAt = None
            return
        if self.dblDueAt is not None and dblNow < self.dblDueAt:
            return
        intEvery = objEngine.settings.objBackup.intEveryMinutes * 60
        dblLast = self._last_backup()
        dblDue = max(dblLast + intEvery, self._dblLastTry + RETRY, (dblRunning or 0) + 300)
        self.dblDueAt = dblDue
        if dblNow < dblDue or objEngine.busy:
            return
        pthWorld = objLayout.worlds / saves.active_world(objLayout) / "Level.sav"
        try:
            blnChanged = pthWorld.stat().st_mtime > dblLast
        except OSError:
            blnChanged = False
        self._dblLastTry = dblNow
        if not blnChanged:
            self.dblDueAt = dblNow + RETRY
            return
        try:
            objEngine.back_up("auto")
            self.dblDueAt = dblNow + intEvery
        except Busy:
            self._dblLastTry = 0.0

    def reload(self) -> None:
        """Plans again with the new settings."""
        self.dblDueAt = None


def create(objEngine: Engine) -> ScheduledBackups:
    """Makes this feature for the engine."""
    return ScheduledBackups(objEngine)
