"""Keeps how much memory the server used on this computer, for each number of players."""

from __future__ import annotations

import contextlib
import math
import time
from dataclasses import dataclass
from pathlib import Path

from .files import read_json, write_json

GB = 1024**3


@dataclass(slots=True)
class Need:
    """How much memory the server used while this many people played."""

    intPlayers: int
    intReadings: int = 0
    dblAverage: float = 0.0
    dblHighest: float = 0.0


class NeedLog:
    """Keeps how much memory the server used with each number of players."""

    STEP = 15.0
    SETTLE = 180.0
    KEEP_EVERY = 300.0

    def __init__(self, pthLocation: Path) -> None:
        """Reads what was measured before."""
        self._pthLocation = pthLocation
        self._dicRows: dict[int, Need] = {}
        self._dblLast = self._dblKept = 0.0
        varStored = read_json(pthLocation)
        for varRaw in varStored if isinstance(varStored, list) else ():
            with contextlib.suppress(TypeError, ValueError, KeyError):
                objRow = Need(
                    int(varRaw["players"]), int(varRaw["readings"]), float(varRaw["average"]), float(varRaw["highest"])
                )
                if objRow.intReadings > 0 and math.isfinite(objRow.dblAverage) and math.isfinite(objRow.dblHighest):
                    self._dicRows[objRow.intPlayers] = objRow

    def note(self, dblStarted: float, intPlayers: int, intMemory: int, dblAt: float | None = None) -> None:
        """Adds a reading. The first minutes after a start are left out, because the world is still loading."""
        dblAt = time.time() if dblAt is None else dblAt
        if dblAt - dblStarted < self.SETTLE or 0 <= dblAt - self._dblLast < self.STEP - 0.5 or intMemory <= 0:
            return
        self._dblLast = dblAt
        dblUsed = intMemory / GB
        objRow = self._dicRows.setdefault(intPlayers, Need(intPlayers))
        objRow.intReadings += 1
        objRow.dblAverage += (dblUsed - objRow.dblAverage) / objRow.intReadings
        objRow.dblHighest = max(objRow.dblHighest, dblUsed)
        if not 0 <= dblAt - self._dblKept < self.KEEP_EVERY:
            self._dblKept = dblAt
            self.keep()

    def rows(self) -> list[Need]:
        """One row for every number of players, fewest first."""
        return [self._dicRows[intPlayers] for intPlayers in sorted(self._dicRows)]

    def keep(self) -> None:
        """Writes what was measured."""
        with contextlib.suppress(OSError):
            write_json(
                self._pthLocation,
                [
                    {
                        "players": objRow.intPlayers,
                        "readings": objRow.intReadings,
                        "average": round(objRow.dblAverage, 3),
                        "highest": round(objRow.dblHighest, 3),
                    }
                    for objRow in self.rows()
                ],
            )

    def clear(self) -> None:
        """Forgets everything that was measured."""
        self._dicRows.clear()
        with contextlib.suppress(OSError):
            self._pthLocation.unlink()
