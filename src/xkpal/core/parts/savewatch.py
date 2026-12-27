"""Notices when the world file stops changing, asks for a save, then checks again."""

from __future__ import annotations

from .. import saves, text
from ..engine import Busy, Engine
from ..events import Kind, Level
from ..features import BaseRuntime
from ..rest import RestError

SETTLE = 60


class SaveWatch(BaseRuntime):
    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)
        self._asked_at: float | None = None
        self._reported = False

    def tick(self, now: float) -> None:
        engine = self.engine
        started = engine.snapshot.started_at
        if started is None or engine.layout is None:
            self._asked_at = None
            self._reported = False
            return
        if engine.busy:
            return
        level = engine.layout.worlds / saves.active_world(engine.layout) / "Level.sav"
        try:
            saved = level.stat().st_mtime
        except OSError:
            saved = 0.0
        quiet = now - max(saved, started)
        if quiet < engine.settings.save_watch.minutes * 60:
            self._asked_at = None
            self._reported = False
            return
        if self._asked_at is None:
            self._asked_at = now
            engine.background(self._ask, "save-check")
        elif now - self._asked_at > SETTLE and not self._reported:
            self._reported = True
            engine.announce_event(
                Kind.SAVE_STALLED,
                "The world is not being saved",
                f"The world file has not changed for {text.duration(quiet)}, even after asking the server to save.",
                Level.ERROR,
            )
            if engine.settings.save_watch.restart:
                try:
                    engine.restart_server(60, reason="The world stopped being saved")
                except Busy:
                    self._reported = False

    def _ask(self) -> None:
        try:
            self.engine.save_world()
        except RestError:
            return


def create(engine: Engine) -> SaveWatch:
    return SaveWatch(engine)
