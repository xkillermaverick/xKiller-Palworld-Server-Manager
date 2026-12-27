"""Restarts the server when its memory use stays above a limit."""

from __future__ import annotations

from .. import text
from ..engine import Busy, Engine
from ..events import Kind, Level
from ..features import BaseRuntime


class MemoryGuard(BaseRuntime):
    """Restarts the server when it uses too much memory for too long."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without a high reading."""
        super().__init__(objEngine)
        self._dblOverSince: float | None = None

    def tick(self, dblNow: float) -> None:
        """Watches the memory and restarts after a warning."""
        objSnapshot = self.objEngine.objSnapshot
        objOptions = self.objEngine.settings.objMemory
        if objSnapshot.dblStartedAt is None or objSnapshot.intMemory < objOptions.dblLimitGb * 1024**3:
            self._dblOverSince = None
            return
        if self._dblOverSince is None:
            self._dblOverSince = dblNow
        if dblNow - self._dblOverSince < objOptions.intMinutes * 60 or self.objEngine.busy:
            return
        intOnline = objSnapshot.objMetrics.intPlayers if objSnapshot.objMetrics else 0
        try:
            self.objEngine.restart_server(
                objOptions.intWarnMinutes * 60 if intOnline else 0, strReason="Memory limit reached"
            )
        except Busy:
            return
        self._dblOverSince = None
        self.objEngine.announce_event(
            Kind.MEMORY_HIGH,
            "Memory limit reached",
            f"The server is using {text.size(objSnapshot.intMemory)}, so it is being restarted.",
            Level.WARNING,
        )


def create(objEngine: Engine) -> MemoryGuard:
    """Makes this feature for the engine."""
    return MemoryGuard(objEngine)
