"""Counts the packets that arrive for the game, to notice a flood.

The game talks through UDP, where nobody can say who sent what without looking into the traffic. The system's own counters
cost nothing to read, so only those are used: how much arrives, and how much is thrown away because it is too much.
"""

from __future__ import annotations

import contextlib
import ctypes
from dataclasses import dataclass
from pathlib import Path

from ..layout import LINUX, WINDOWS

# More than this is not needed for a game, whatever the number of players.
PLENTY = 10_000
EACH = 600
# So many are thrown away each second only when far too much arrives.
LOST = 500
# The server is slow below this many rounds a second.
SLOW = 25


@dataclass(frozen=True, slots=True)
class Count:
    """How many packets arrived and how many were thrown away, since the computer started."""

    intArrived: int
    intLost: int


@dataclass(frozen=True, slots=True)
class Rate:
    """The same for one second."""

    dblArrived: float
    dblLost: float

    def flood(self, intPlayers: int, intFps: int) -> bool:
        """Says if this is more than the players can be the reason for. Much traffic alone can also be a download."""
        blnMuch = self.dblArrived > PLENTY + EACH * intPlayers
        return self.dblLost > LOST or (blnMuch and 0 < intFps < SLOW)


class _UdpStatistics(ctypes.Structure):
    """What Windows fills in: MIB_UDPSTATS."""

    _fields_ = [(strName, ctypes.c_uint32) for strName in ("intArrived", "intNoPort", "intErrors", "intSent", "intPorts")]


def read(intPort: int) -> Count | None:
    """The counters as they are now, or None where the system has none."""
    with contextlib.suppress(OSError, ValueError, IndexError, AttributeError):
        if LINUX:
            return Count(_arrived(Path("/proc/net/snmp").read_text(encoding="ascii")), _dropped(intPort))
        if WINDOWS:
            objStatistics = _UdpStatistics()
            if ctypes.windll.iphlpapi.GetUdpStatistics(ctypes.byref(objStatistics)) == 0:
                return Count(objStatistics.intArrived, objStatistics.intErrors)
    return None


def _arrived(strText: str) -> int:
    """How many packets arrived, from the table that Linux keeps: one line with names, one with numbers."""
    lstNames, lstNumbers = (strLine.split() for strLine in strText.splitlines() if strLine.startswith("Udp:"))
    return int(lstNumbers[lstNames.index("InDatagrams")])


def _dropped(intPort: int) -> int:
    """How many packets for this port Linux threw away. It is the last number of each line."""
    intAll = 0
    for strName in ("udp", "udp6"):
        with contextlib.suppress(FileNotFoundError):
            for strLine in Path("/proc/net", strName).read_text(encoding="ascii").splitlines()[1:]:
                lstParts = strLine.split()
                if int(lstParts[1].rpartition(":")[2], 16) == intPort:
                    intAll += int(lstParts[-1])
    return intAll


class Packets:
    """Turns the counters into packets for each second."""

    def __init__(self) -> None:
        """Starts without a first number."""
        self._objLast: Count | None = None
        self._dblLast = 0.0

    def rate(self, objCount: Count | None, dblNow: float) -> Rate | None:
        """What arrived since the last look. Nothing at the first one, and when a counter began again."""
        objLast, dblTime = self._objLast, dblNow - self._dblLast
        self._objLast, self._dblLast = objCount, dblNow
        if objCount is None or objLast is None or not 1 <= dblTime < 120:
            return None
        intArrived, intLost = objCount.intArrived - objLast.intArrived, objCount.intLost - objLast.intLost
        return Rate(intArrived / dblTime, intLost / dblTime) if intArrived >= 0 and intLost >= 0 else None
