"""Notices when the world file stops changing, asks for a save, then checks again."""

from __future__ import annotations

from .. import saves, text
from ..engine import Busy, Engine
from ..events import Kind, Level
from ..features import BaseRuntime
from ..rest import RestError

SETTLE = 60


class SaveWatch(BaseRuntime):
    """Notices when the world is no longer saved."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without a warning."""
        super().__init__(objEngine)
        self._dblAskedAt: float | None = None
        self._blnReported = False

    def tick(self, dblNow: float) -> None:
        """Asks for a save when the last one is too old, and reports it if that does not help."""
        objEngine = self.objEngine
        dblStarted = objEngine.objSnapshot.dblStartedAt
        if dblStarted is None or objEngine.objLayout is None:
            self._dblAskedAt = None
            self._blnReported = False
            return
        if objEngine.busy:
            return
        pthLevel = objEngine.objLayout.worlds / saves.active_world(objEngine.objLayout) / "Level.sav"
        try:
            dblSaved = pthLevel.stat().st_mtime
        except OSError:
            dblSaved = 0.0
        dblQuiet = dblNow - max(dblSaved, dblStarted)
        if dblQuiet < objEngine.settings.objSaveWatch.intMinutes * 60:
            self._dblAskedAt = None
            self._blnReported = False
            return
        if self._dblAskedAt is None:
            self._dblAskedAt = dblNow
            objEngine.background(self._ask, "save-check")
        elif dblNow - self._dblAskedAt > SETTLE and not self._blnReported:
            self._blnReported = True
            objEngine.announce_event(
                Kind.SAVE_STALLED,
                "The world is not being saved",
                f"The world file has not changed for {text.duration(dblQuiet)}, even after asking the server to save.",
                Level.ERROR,
            )
            if objEngine.settings.objSaveWatch.blnRestart:
                try:
                    objEngine.restart_server(60, strReason="The world stopped being saved")
                except Busy:
                    self._blnReported = False

    def _ask(self) -> None:
        """Asks the server to save. No answer is noticed at the next look."""
        try:
            self.objEngine.save_world()
        except RestError:
            return


def create(objEngine: Engine) -> SaveWatch:
    """Makes this feature for the engine."""
    return SaveWatch(objEngine)
