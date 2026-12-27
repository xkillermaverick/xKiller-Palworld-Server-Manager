"""A fixed-size window of recent readings. Memory use never grows."""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Sample:
    """The server's numbers at one moment."""

    dblAt: float
    dblCpu: float
    intMemory: int
    intPlayers: int
    intFps: int


class MetricHistory:
    """One reading every ``step`` seconds for six hours by default."""

    def __init__(self, dblStep: float = 15.0, intLimit: int = 1440) -> None:
        """Keeps the last hours in memory for the graphs."""
        self._dblStep = dblStep
        self._lstSamples: deque[Sample] = deque(maxlen=intLimit)
        self._lckGuard = threading.Lock()

    def add(self, dblCpu: float, intMemory: int, intPlayers: int, intFps: int, dblAt: float | None = None) -> None:
        """Adds a reading, at most one for every step."""
        dblAt = time.time() if dblAt is None else dblAt
        with self._lckGuard:
            if self._lstSamples and dblAt - self._lstSamples[-1].dblAt < self._dblStep - 0.5:
                return
            self._lstSamples.append(Sample(dblAt, dblCpu, intMemory, intPlayers, intFps))

    def samples(self) -> list[Sample]:
        """All readings, oldest first."""
        with self._lckGuard:
            return list(self._lstSamples)
