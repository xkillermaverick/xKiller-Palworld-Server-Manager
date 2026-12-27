"""Planned restarts, by time of day or by hours of uptime."""

from __future__ import annotations

from datetime import datetime, timedelta

from ..engine import Busy, Engine
from ..features import BaseRuntime
from ..schedule import next_daily


class ScheduledRestart(BaseRuntime):
    """Restarts the server at fixed times or after so many hours."""

    def __init__(self, objEngine: Engine) -> None:
        """Nothing is planned until the first look."""
        super().__init__(objEngine)
        self.dblDueAt: float | None = None
        self._dblHandled: float | None = None
        self._blnHolding = False

    def _next(self, dblNow: float) -> float | None:
        """The next planned restart."""
        objOptions = self.objEngine.settings.objRestart
        dblStarted = self.objEngine.objSnapshot.dblStartedAt
        if dblStarted is None:
            return None
        if objOptions.strMode == "interval":
            dblStep = objOptions.dblEveryHours * 3600
            intPassed = int((dblNow - dblStarted) // dblStep) + 1
            return dblStarted + intPassed * dblStep
        dtmMoment = next_daily(datetime.fromtimestamp(dblNow), objOptions.lstTimes, objOptions.lstDays)
        return dtmMoment.timestamp() if dtmMoment else None

    def _after(self, dblMoment: float) -> float | None:
        """The next one, shown while the current one is being carried out."""
        objOptions = self.objEngine.settings.objRestart
        if objOptions.strMode == "interval":
            return dblMoment + objOptions.dblEveryHours * 3600
        dtmLater = next_daily(
            datetime.fromtimestamp(dblMoment) + timedelta(seconds=1), objOptions.lstTimes, objOptions.lstDays
        )
        return dtmLater.timestamp() if dtmLater else None

    def tick(self, dblNow: float) -> None:
        """Restarts when it is time, or waits for an empty server if the user wants that."""
        objSnapshot = self.objEngine.objSnapshot
        if objSnapshot.dblStartedAt is None:
            self.dblDueAt = None
            self._blnHolding = False
            return
        objOptions = self.objEngine.settings.objRestart
        intOnline = objSnapshot.objMetrics.intPlayers if objSnapshot.objMetrics else 0
        if self._blnHolding:
            self.dblDueAt = dblNow
            if intOnline == 0 and self._go(0):
                self._blnHolding = False
            return
        dblDue = self._next(dblNow)
        if dblDue is not None and dblDue == self._dblHandled:
            self.dblDueAt = self._after(dblDue)
            return
        self.dblDueAt = dblDue
        intWarn = objOptions.intWarnMinutes * 60
        if dblDue is None or dblNow < dblDue - intWarn:
            return
        if objOptions.blnWaitUntilEmpty and intOnline:
            self._dblHandled = dblDue
            self._blnHolding = True
        elif self._go(round(max(0.0, dblDue - dblNow)) if intOnline else 0, blnWait=intOnline == 0 and dblNow < dblDue):
            self._dblHandled = dblDue

    def _go(self, intSeconds: int, *, blnWait: bool = False) -> bool:
        """With nobody online there is no one to warn, so wait for the exact time instead."""
        if blnWait:
            return False
        try:
            self.objEngine.restart_server(intSeconds, strReason="Scheduled restart")
        except Busy:
            return False
        return True

    def reload(self) -> None:
        """Plans again with the new settings."""
        self._blnHolding = False


def create(objEngine: Engine) -> ScheduledRestart:
    """Makes this feature for the engine."""
    return ScheduledRestart(objEngine)
