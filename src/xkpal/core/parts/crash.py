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
    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)
        self._attempts: deque[float] = deque(maxlen=100)
        self._retry_at: float | None = None
        self._watching = False
        self._answered: float | None = None
        self._answered_for: float | None = None

    def server_crashed(self) -> None:
        self._plan(time.time())

    def _plan(self, now: float) -> None:
        options = self.engine.settings.crash
        while self._attempts and now - self._attempts[0] > options.window_minutes * 60:
            self._attempts.popleft()
        if len(self._attempts) >= options.max_restarts:
            self._retry_at = None
            self._watching = False
            self.engine.announce_event(
                Kind.GAVE_UP,
                "Server keeps crashing",
                f"It failed {len(self._attempts)} times in {options.window_minutes} minutes, so it was left stopped. "
                "Open Console to see the last messages.",
                Level.ERROR,
            )
            return
        delay = DELAYS[min(len(self._attempts), len(DELAYS) - 1)]
        self._retry_at = now + delay
        self.engine.announce_event(Kind.NOTE, "Restart planned", f"Trying again in {text.duration(delay)}")

    def tick(self, now: float) -> None:
        engine = self.engine
        started = engine.snapshot.started_at
        if started is not None:
            self._retry_at = None
            if self._watching and now - started > SETTLED:
                self._watching = False
            self._check_frozen(now, started)
            return
        if engine.busy:
            return
        if self._retry_at is not None:
            if now < self._retry_at:
                return
            self._retry_at = None
            self._attempts.append(now)
            self._watching = True
            try:
                engine.start_server()
            except Busy:
                self._attempts.pop()
                self._retry_at = now + 5
        elif self._watching:
            # The start job itself failed, so there was no running server to notice crashing.
            self._watching = False
            self._plan(now)

    def _check_frozen(self, now: float, started: float) -> None:
        """A server that answered before and has now gone quiet is stuck, even though it still runs."""
        engine = self.engine
        minutes = engine.settings.crash.frozen_minutes
        if engine.snapshot.link is Link.READY or self._answered_for != started or engine.busy:
            if engine.snapshot.link is Link.READY or engine.busy:
                self._answered = now
                self._answered_for = started if engine.snapshot.link is Link.READY else self._answered_for
            return
        if not minutes or engine.snapshot.link is not Link.WAITING or self._answered is None:
            return
        if now - self._answered >= minutes * 60:
            self._answered = None
            title = "Server stopped answering"
            engine.announce_event(
                Kind.CRASHED, title, f"Nothing for {text.duration(minutes * 60)}, so it is being restarted.", Level.ERROR
            )
            with contextlib.suppress(Busy):
                engine.restart_server(0, reason=title)

    def cancel(self) -> None:
        """The user stopped the server on purpose."""
        self._retry_at = None
        self._watching = False


def create(engine: Engine) -> CrashRestart:
    return CrashRestart(engine)
