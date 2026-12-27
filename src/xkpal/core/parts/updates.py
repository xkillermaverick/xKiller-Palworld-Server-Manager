"""Checks Steam for a newer Palworld server and can install it when it is safe to."""

from __future__ import annotations

from ..engine import Busy, Engine
from ..events import Kind, Level
from ..features import BaseRuntime
from ..steamcmd import SteamError
from ..tasks import Cancelled, Task


class ServerUpdates(BaseRuntime):
    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)
        self._next_check = 0.0
        self._announced = ""
        self._checking = False
        self._task: Task | None = None
        self.available = ""
        self.checked_at: float | None = None

    def start(self) -> None:
        import time

        self._next_check = time.time() + 30

    def tick(self, now: float) -> None:
        engine = self.engine
        if self.available and engine.settings.server_update.install and not engine.busy:
            self._install()
            return
        if now < self._next_check or self._checking or engine.busy or engine.layout is None:
            return
        if not engine.layout.installed:
            return
        self._next_check = now + engine.settings.server_update.check_hours * 3600
        self._checking = True
        engine.background(lambda: self._check(now), "server-update-check")

    def check_now(self) -> None:
        self._next_check = 0.0
        self.engine.wake()

    def _check(self, now: float) -> None:
        engine = self.engine
        self._task = Task("Checking for updates")
        try:
            assert engine.layout is not None
            installed = engine.layout.installed_build()
            if not engine.steam_lock.acquire(timeout=1):
                return
            try:
                latest = engine.steamcmd.latest_build(self._task)
            finally:
                engine.steam_lock.release()
            self.checked_at = now
            self.available = latest if latest and installed and latest != installed else ""
            if self.available and self._announced != latest:
                self._announced = latest
                engine.announce_event(Kind.UPDATE_AVAILABLE, "Palworld update available", f"Build {latest}", Level.WARNING)
        except (SteamError, Cancelled):
            self._next_check = now + 900
        finally:
            self._checking = False
            self._task = None

    def _install(self) -> None:
        online = self.engine.snapshot.metrics.players if self.engine.snapshot.metrics else 0
        warn = self.engine.settings.server_update.warn_minutes * 60
        try:
            self.engine.install_server(seconds=warn if online else 0)
        except Busy:
            return
        self.available = ""

    def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()


def create(engine: Engine) -> ServerUpdates:
    return ServerUpdates(engine)
