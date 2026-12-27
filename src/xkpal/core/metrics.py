"""A fixed-size window of recent readings. Memory use never grows."""

from __future__ import annotations

import threading
import time
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Sample:
    at: float
    cpu: float
    memory: int
    players: int
    fps: int


class MetricHistory:
    """One reading every ``step`` seconds for six hours by default."""

    def __init__(self, step: float = 15.0, limit: int = 1440) -> None:
        self._step = step
        self._samples: deque[Sample] = deque(maxlen=limit)
        self._lock = threading.Lock()

    def add(self, cpu: float, memory: int, players: int, fps: int, at: float | None = None) -> None:
        at = time.time() if at is None else at
        with self._lock:
            if self._samples and at - self._samples[-1].at < self._step - 0.5:
                return
            self._samples.append(Sample(at, cpu, memory, players, fps))

    def samples(self) -> list[Sample]:
        with self._lock:
            return list(self._samples)
