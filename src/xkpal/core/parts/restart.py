"""Planned restarts, by time of day or by hours of uptime."""

from __future__ import annotations

from datetime import datetime, timedelta

from ..engine import Busy, Engine
from ..features import BaseRuntime
from ..schedule import next_daily


class ScheduledRestart(BaseRuntime):
    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)
        self.due_at: float | None = None
        self._handled: float | None = None
        self._holding = False

    def _next(self, now: float) -> float | None:
        options = self.engine.settings.restart
        started = self.engine.snapshot.started_at
        if started is None:
            return None
        if options.mode == "interval":
            step = options.every_hours * 3600
            passed = int((now - started) // step) + 1
            return started + passed * step
        moment = next_daily(datetime.fromtimestamp(now), options.times, options.days)
        return moment.timestamp() if moment else None

    def _after(self, moment: float) -> float | None:
        """The next one, shown while the current one is being carried out."""
        options = self.engine.settings.restart
        if options.mode == "interval":
            return moment + options.every_hours * 3600
        later = next_daily(datetime.fromtimestamp(moment) + timedelta(seconds=1), options.times, options.days)
        return later.timestamp() if later else None

    def tick(self, now: float) -> None:
        snapshot = self.engine.snapshot
        if snapshot.started_at is None:
            self.due_at = None
            self._holding = False
            return
        options = self.engine.settings.restart
        online = snapshot.metrics.players if snapshot.metrics else 0
        if self._holding:
            self.due_at = now
            if online == 0 and self._go(0):
                self._holding = False
            return
        due = self._next(now)
        if due is not None and due == self._handled:
            self.due_at = self._after(due)
            return
        self.due_at = due
        warn = options.warn_minutes * 60
        if due is None or now < due - warn:
            return
        if options.wait_until_empty and online:
            self._handled = due
            self._holding = True
        elif self._go(round(max(0.0, due - now)) if online else 0, wait=online == 0 and now < due):
            self._handled = due

    def _go(self, seconds: int, *, wait: bool = False) -> bool:
        """With nobody online there is no one to warn, so wait for the exact time instead."""
        if wait:
            return False
        try:
            self.engine.restart_server(seconds, reason="Scheduled restart")
        except Busy:
            return False
        return True

    def reload(self) -> None:
        self._holding = False


def create(engine: Engine) -> ScheduledRestart:
    return ScheduledRestart(engine)
