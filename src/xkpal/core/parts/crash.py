"""Brings the server back after a crash, slower each time, and stops if it keeps failing."""

from __future__ import annotations

import contextlib
import time
from collections import deque

from .. import text
from ..engine import Busy, Engine, Link
from ..events import Kind, Level
from ..features import BaseRuntime

DELAYS = (5, 15, 45, 120, 300)
SETTLED = 60


class CrashRestart(BaseRuntime):
    """Starts the server again after a crash, but not for ever."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without any failed attempts."""
        super().__init__(objEngine)
        self._lstAttempts: deque[float] = deque(maxlen=100)
        self._dblRetryAt: float | None = None
        self._blnWatching = False
        self._dblAnswered: float | None = None
        self._dblAnsweredFor: float | None = None

    def server_crashed(self) -> None:
        """The engine calls this when the server is suddenly gone."""
        self._plan(time.time())

    def _plan(self, dblNow: float) -> None:
        """Plans the next start, later after every failure, or gives up."""
        objOptions = self.objEngine.settings.objCrash
        while self._lstAttempts and dblNow - self._lstAttempts[0] > objOptions.intWindowMinutes * 60:
            self._lstAttempts.popleft()
        if len(self._lstAttempts) >= objOptions.intMaxRestarts:
            self._dblRetryAt = None
            self._blnWatching = False
            self.objEngine.announce_event(
                Kind.GAVE_UP,
                "Server keeps crashing",
                f"It failed {len(self._lstAttempts)} times in {objOptions.intWindowMinutes} minutes, so it was left stopped. "
                "Open Console to see the last messages.",
                Level.ERROR,
            )
            return
        intDelay = DELAYS[min(len(self._lstAttempts), len(DELAYS) - 1)]
        self._dblRetryAt = dblNow + intDelay
        self.objEngine.announce_event(Kind.NOTE, "Restart planned", f"Trying again in {text.duration(intDelay)}")

    def tick(self, dblNow: float) -> None:
        """Starts the server when it is time and watches if it stays up."""
        objEngine = self.objEngine
        dblStarted = objEngine.objSnapshot.dblStartedAt
        if dblStarted is not None:
            self._dblRetryAt = None
            if self._blnWatching and dblNow - dblStarted > SETTLED:
                self._blnWatching = False
            self._check_frozen(dblNow, dblStarted)
            return
        if objEngine.busy:
            return
        if self._dblRetryAt is not None:
            if dblNow < self._dblRetryAt:
                return
            self._dblRetryAt = None
            self._lstAttempts.append(dblNow)
            self._blnWatching = True
            try:
                objEngine.start_server(blnLook=False)
            except Busy:
                self._lstAttempts.pop()
                self._dblRetryAt = dblNow + 5
        elif self._blnWatching:
            # The start job itself failed, so there was no running server to notice crashing.
            self._blnWatching = False
            self._plan(dblNow)

    def _check_frozen(self, dblNow: float, dblStarted: float) -> None:
        """A server that answered before and has now gone quiet is stuck, even though it still runs."""
        objEngine = self.objEngine
        intMinutes = objEngine.settings.objCrash.intFrozenMinutes
        if objEngine.objSnapshot.enmLink is Link.READY or self._dblAnsweredFor != dblStarted or objEngine.busy:
            if objEngine.objSnapshot.enmLink is Link.READY or objEngine.busy:
                self._dblAnswered = dblNow
                self._dblAnsweredFor = dblStarted if objEngine.objSnapshot.enmLink is Link.READY else self._dblAnsweredFor
            return
        if not intMinutes or objEngine.objSnapshot.enmLink is not Link.WAITING or self._dblAnswered is None:
            return
        if dblNow - self._dblAnswered >= intMinutes * 60:
            self._dblAnswered = None
            strTitle = "Server stopped answering"
            objEngine.announce_event(
                Kind.CRASHED,
                strTitle,
                f"Nothing for {text.duration(intMinutes * 60)}, so it is being restarted.",
                Level.ERROR,
            )
            with contextlib.suppress(Busy):
                objEngine.restart_server(0, strReason=strTitle)

    def cancel(self) -> None:
        """The user stopped the server on purpose."""
        self._dblRetryAt = None
        self._blnWatching = False


def create(objEngine: Engine) -> CrashRestart:
    """Makes this feature for the engine."""
    return CrashRestart(objEngine)
