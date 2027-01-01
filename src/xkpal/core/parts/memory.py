"""Restarts the server when its memory use stays above a limit."""

from __future__ import annotations

from ..allowance import MemoryWatch
from ..engine import Engine
from ..features import BaseRuntime


class MemoryGuard(BaseRuntime):
    """Restarts the server when it uses too much memory for too long."""

    def __init__(self, objEngine: Engine) -> None:
        """Starts without a high reading."""
        super().__init__(objEngine)
        self._objWatch = MemoryWatch(objEngine)

    def tick(self, dblNow: float) -> None:
        """Watches the memory."""
        objOptions = self.objEngine.settings.objMemory
        self._objWatch.look(dblNow, objOptions.dblLimitGb, objOptions.intMinutes, objOptions.intWarnMinutes)


def create(objEngine: Engine) -> MemoryGuard:
    """Makes this feature for the engine."""
    return MemoryGuard(objEngine)
