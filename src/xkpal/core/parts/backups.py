"""Backups on a timer. Nothing is copied when the world has not changed or nobody has played since the last one."""

from __future__ import annotations

import time

from .. import saves
from ..backup import list_backups
from ..engine import Busy, Engine
from ..features import BaseRuntime

# How long to wait after a backup that failed, and before looking again when there was nothing to back up. In seconds.
RETRY, AGAIN = 600, 30


class ScheduledBackups(BaseRuntime):
    """Backs up the world every so many minutes."""

    def __init__(self, objEngine: Engine) -> None:
        """Nothing is planned until the first look."""
        super().__init__(objEngine)
        self.dblDueAt: float | None = None
        self._dblLastTry = 0.0
        self._dblLookAt = 0.0
        # When somebody was seen in the world last. Before this app was opened anybody may have played.
        self._dblPlayedAt = time.time()

    def _last_backup(self) -> float:
        """The moment of the newest backup, whoever asked for it."""
        lstBackups = list_backups(self.objEngine.backup_folder)
        return lstBackups[0].dblMadeAt if lstBackups else 0.0

    def _look_who_plays(self, dblNow: float) -> None:
        """Notes when somebody is in the world. A server that does not tell counts as one with players."""
        objNow = self.objEngine.objSnapshot
        if objNow.running and (objNow.objMetrics is None or objNow.objMetrics.intPlayers):
            self._dblPlayedAt = dblNow

    def tick(self, dblNow: float) -> None:
        """Makes a backup when it is time."""
        self._look_who_plays(dblNow)
        objEngine = self.objEngine
        objLayout = objEngine.objLayout
        dblRunning = objEngine.objSnapshot.dblStartedAt
        if objLayout is None or (objEngine.settings.objBackup.blnOnlyWhenRunning and dblRunning is None):
            self.dblDueAt = None
            return
        if dblNow < max(self._dblLookAt, self.dblDueAt or 0):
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
        # What the last players did is saved with the first backup after they left.
        if objEngine.settings.objBackup.blnOnlyWhenPlayed and self._dblPlayedAt <= dblLast:
            blnChanged = False
        if not blnChanged:
            self.dblDueAt, self._dblLookAt = None, dblNow + AGAIN
            return
        self._dblLastTry = dblNow
        try:
            objEngine.back_up("auto")
            self.dblDueAt = dblNow + intEvery
        except Busy:
            self._dblLastTry = 0.0

    def reload(self) -> None:
        """Plans again with the new settings."""
        self.dblDueAt, self._dblLookAt = None, 0.0


def create(objEngine: Engine) -> ScheduledBackups:
    """Makes this feature for the engine."""
    return ScheduledBackups(objEngine)
