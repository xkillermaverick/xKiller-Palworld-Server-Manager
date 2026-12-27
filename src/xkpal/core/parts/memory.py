"""Restarts the server when its memory use stays above a limit."""

from __future__ import annotations

from .. import text
from ..engine import Busy, Engine
from ..events import Kind, Level
from ..features import BaseRuntime


class MemoryGuard(BaseRuntime):
    def __init__(self, engine: Engine) -> None:
        super().__init__(engine)
        self._over_since: float | None = None

    def tick(self, now: float) -> None:
        snapshot = self.engine.snapshot
        options = self.engine.settings.memory
        if snapshot.started_at is None or snapshot.memory < options.limit_gb * 1024**3:
            self._over_since = None
            return
        if self._over_since is None:
            self._over_since = now
        if now - self._over_since < options.minutes * 60 or self.engine.busy:
            return
        online = snapshot.metrics.players if snapshot.metrics else 0
        try:
            self.engine.restart_server(options.warn_minutes * 60 if online else 0, reason="Memory limit reached")
        except Busy:
            return
        self._over_since = None
        self.engine.announce_event(
            Kind.MEMORY_HIGH,
            "Memory limit reached",
            f"The server is using {text.size(snapshot.memory)}, so it is being restarted.",
            Level.WARNING,
        )


def create(engine: Engine) -> MemoryGuard:
    return MemoryGuard(engine)
