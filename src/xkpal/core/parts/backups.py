"""Backups on a timer. Nothing is copied when the world has not changed."""

from __future__ import annotations

from .. import saves
from ..backup import list_backups
from ..engine import Busy, Engine
from ..features import BaseRuntime

RETRY = 600


class ScheduledBackups(BaseRuntime):
    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)
        self.due_at: float | None = None
        self._last_try = 0.0

    def _last_backup(self) -> float:
        backups = list_backups(self.engine.backup_folder)
        return backups[0].made_at if backups else 0.0

    def tick(self, now: float) -> None:
        engine = self.engine
        layout = engine.layout
        running = engine.snapshot.started_at
        if layout is None or (engine.settings.backup.only_when_running and running is None):
            self.due_at = None
            return
        if self.due_at is not None and now < self.due_at:
            return
        every = engine.settings.backup.every_minutes * 60
        last = self._last_backup()
        due = max(last + every, self._last_try + RETRY, (running or 0) + 300)
        self.due_at = due
        if now < due or engine.busy:
            return
        world = layout.worlds / saves.active_world(layout) / "Level.sav"
        try:
            changed = world.stat().st_mtime > last
        except OSError:
            changed = False
        self._last_try = now
        if not changed:
            self.due_at = now + RETRY
            return
        try:
            engine.back_up("auto")
            self.due_at = now + every
        except Busy:
            self._last_try = 0.0

    def reload(self) -> None:
        self.due_at = None


def create(engine: Engine) -> ScheduledBackups:
    return ScheduledBackups(engine)
