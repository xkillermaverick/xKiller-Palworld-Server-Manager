"""The server's numbers over time: every few seconds for six hours, and every five minutes for a week.

Both lists have a fixed length, so memory use never grows. Only the week is kept in a file.
"""

from __future__ import annotations

import contextlib
import itertools
import json
import math
import threading
import time
from collections import deque
from collections.abc import Sequence
from dataclasses import astuple, dataclass
from pathlib import Path

from .files import read_json, write_atomic

STEP = 15.0  # So many seconds between two readings of the last hours.
HOURS = 6 * 3600.0
SLOT = 300.0  # So many seconds become one reading of the week.
WEEK = 7 * 24 * 3600.0
WRITE_EVERY = 600.0  # The file is written at most this often.
# Longer than this without a reading means that the server was off, or that nobody looked. The curve stops there.
BREAK = 2.2 * SLOT


@dataclass(frozen=True, slots=True)
class Sample:
    """The server's numbers at one moment."""

    dblAt: float
    dblCpu: float
    intMemory: int
    intPlayers: int
    intFps: int


def stretches[Reading](lstReadings: Sequence[Reading], lstTimes: Sequence[float]) -> list[list[Reading]]:
    """The readings in pieces, cut wherever there was a pause."""
    if not lstReadings:
        return []
    lstPieces = [[lstReadings[0]]]
    for (dblBefore, dblAfter), objReading in zip(itertools.pairwise(lstTimes), lstReadings[1:], strict=True):
        if dblAfter - dblBefore > BREAK:
            lstPieces.append([])
        lstPieces[-1].append(objReading)
    return lstPieces


def _together(lstPart: Sequence[Sample]) -> Sample:
    """One reading out of several: the most players and memory, and the average of the rest."""
    intMany = len(lstPart)
    # A server that is still starting has no speed yet, which says nothing about how fast it is.
    lstSpeeds = [objOne.intFps for objOne in lstPart if objOne.intFps]
    return Sample(
        round(lstPart[-1].dblAt),
        round(sum(objOne.dblCpu for objOne in lstPart) / intMany, 1),
        max(objOne.intMemory for objOne in lstPart),
        max(objOne.intPlayers for objOne in lstPart),
        round(sum(lstSpeeds) / len(lstSpeeds)) if lstSpeeds else 0,
    )


def pieces(lstSamples: Sequence[Sample], intMost: int) -> list[list[Sample]]:
    """The readings cut at every pause, and put together until about as many are left as a screen can show."""
    intEach = max(1, math.ceil(len(lstSamples) / intMost))
    return [
        [_together(lstPart) for lstPart in itertools.batched(lstPiece, intEach, strict=False)]
        for lstPiece in stretches(lstSamples, [objOne.dblAt for objOne in lstSamples])
    ]


class MetricHistory:
    """What the graphs are drawn from."""

    def __init__(self, pthKept: Path | None = None) -> None:
        """Reads the week that was kept. Its last hours stand in until there are newer readings."""
        self._pthKept = pthKept
        self._lstSamples: deque[Sample] = deque(maxlen=round(HOURS / STEP))
        self._lstWeek: deque[Sample] = deque(maxlen=round(WEEK / SLOT))
        self._lstPart: list[Sample] = []
        self._dblWritten = 0.0
        self._lckGuard = threading.Lock()
        self._read()

    def _read(self) -> None:
        """Takes what makes sense from the file."""
        varKept = read_json(self._pthKept) if self._pthKept is not None else None
        dblNow, dblLast = time.time(), 0.0
        for varRow in varKept if isinstance(varKept, list) else []:
            try:
                dblAt, dblCpu, intMemory, intPlayers, intFps = varRow
                objOne = Sample(float(dblAt), float(dblCpu), int(intMemory), int(intPlayers), int(intFps))
            except (TypeError, ValueError, OverflowError):
                continue
            blnSane = all(0 <= dblValue < 1e15 for dblValue in astuple(objOne))
            if blnSane and max(dblLast, dblNow - WEEK) < objOne.dblAt <= dblNow:
                dblLast = objOne.dblAt
                self._lstWeek.append(objOne)
        self._lstSamples.extend(objOne for objOne in self._lstWeek if objOne.dblAt >= dblNow - HOURS)

    def add(self, dblCpu: float, intMemory: int, intPlayers: int, intFps: int, dblAt: float | None = None) -> None:
        """Adds a reading, at most one for every step."""
        dblAt = time.time() if dblAt is None else dblAt
        with self._lckGuard:
            if self._lstSamples and 0 <= dblAt - self._lstSamples[-1].dblAt < STEP - 0.5:
                return
            objNew = Sample(dblAt, dblCpu, intMemory, intPlayers, intFps)
            # A clock that was set back would draw the curve backwards.
            for lstAll in (self._lstSamples, self._lstPart, self._lstWeek):
                while lstAll and lstAll[-1].dblAt > dblAt:
                    lstAll.pop()
            self._lstSamples.append(objNew)
            if self._lstPart and dblAt // SLOT != self._lstPart[0].dblAt // SLOT:
                self._close_part()
            self._lstPart.append(objNew)
        if dblAt - self._dblWritten >= WRITE_EVERY or dblAt < self._dblWritten:
            self._dblWritten = dblAt
            self.keep()

    def _close_part(self) -> None:
        """Five minutes are over: they become one reading of the week."""
        objDone = _together(self._lstPart)
        self._lstPart = []
        self._lstWeek.append(objDone)

    def keep(self) -> None:
        """Writes the week into its file. A disk that is full only costs the graph."""
        if self._pthKept is None or not (lstWeek := self.week()):
            return
        # Without spaces and lines of its own for each number, it stays a small file.
        strRows = ",\n".join(json.dumps(astuple(objOne), separators=(",", ":")) for objOne in lstWeek)
        with contextlib.suppress(OSError):
            write_atomic(self._pthKept, f"[\n{strRows}\n]\n".encode())

    def samples(self) -> list[Sample]:
        """The last hours, oldest first."""
        with self._lckGuard:
            lstAll = list(self._lstSamples)
        # Without new readings the old ones stay, but the ones from the file do not reach back further than this.
        return [objOne for objOne in lstAll if objOne.dblAt >= lstAll[-1].dblAt - HOURS] if lstAll else []

    def week(self) -> list[Sample]:
        """The last seven days, oldest first, with the five minutes that are not over yet."""
        with self._lckGuard:
            lstAll = [*self._lstWeek, *([_together(self._lstPart)] if self._lstPart else [])]
        return [objOne for objOne in lstAll if objOne.dblAt >= time.time() - WEEK]
