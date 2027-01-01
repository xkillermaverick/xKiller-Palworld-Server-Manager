"""Time online: how long the server was there on each day, how long it was closed on purpose, and when it broke.

What broke it is kept too, so a promise about the time online can be proven. A server that somebody closed and left
closed counts for nothing. While this app is closed nobody looks, and that time is said as well instead of being guessed.
"""

from __future__ import annotations

import contextlib
import math
import threading
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

from .events import Event, Kind
from .files import from_row, read_json, to_row, write_json

UP, PLANNED, BROKEN, UNKNOWN = TIMES = ("up", "planned", "broken", "unknown")
OFF = "off"
# What the engine sees besides these: the app works on the server, or the server is not running.
BUSY, DOWN = "busy", "down"
COUNTED = {Kind.RESTARTING: "restarts", Kind.CRASHED: "crashes", Kind.BACKUP_DONE: "backups"}
# What was done for the server, for the report of a month.
DONE = frozenset({Kind.UPDATED, Kind.RESTORED})
NOTHING_DONE = "Server is up to date"
LONGEST = 300.0  # Two looks further apart have a gap between them in which nobody looked.
KEEP_EVERY = 120.0
DAYS_KEPT, ROWS_KEPT = 400, 500
REASON = 900.0  # So many seconds after a crash the detective may still say what it was.


@dataclass(slots=True)
class Break:
    """One time the server was gone without being asked."""

    dblFrom: float = 0.0
    dblTo: float = 0.0  # 0 while it is not back yet.
    strWhy: str = ""


@dataclass(slots=True)
class Done:
    """Something that was done for the server."""

    dblAt: float = 0.0
    strTitle: str = ""
    strDetail: str = ""


def _next(strBefore: str, strSeen: str) -> str:
    """What the time counts as from now on. A server that broke stays broken until it is back or somebody closes it."""
    if strSeen == BUSY:
        return strBefore if strBefore in (OFF, BROKEN) else PLANNED
    if strSeen == DOWN:
        return BROKEN if strBefore == BROKEN else OFF
    return strSeen


def _by_day(dblFrom: float, dblTo: float) -> Iterator[tuple[str, float]]:
    """A stretch of time, cut at every midnight."""
    while dblFrom < dblTo:
        dtmDay = datetime.fromtimestamp(dblFrom).replace(hour=0, minute=0, second=0, microsecond=0)
        dblEnd = min(dblTo, (dtmDay + timedelta(days=1)).timestamp())
        yield dtmDay.date().isoformat(), dblEnd - dblFrom
        dblFrom = dblEnd


def share(dicTimes: dict[str, float]) -> float | None:
    """How much of the time the server was there, in percent and never rounded up. What was planned does not count."""
    dblAll = dicTimes[UP] + dicTimes[BROKEN]
    return math.floor(dicTimes[UP] / dblAll * 10000) / 100 if dblAll else None


def owed(dicTimes: dict[str, float], dblPromise: float) -> float:
    """The seconds it was gone for longer than the promise allows."""
    return max(0.0, dicTimes[BROKEN] - (1 - dblPromise / 100) * (dicTimes[UP] + dicTimes[BROKEN]))


class OnlineLog:
    """Every day with its times and numbers, everything that broke, and what was done."""

    def __init__(self, pthLocation: Path) -> None:
        """Reads the file. What cannot be read in it is left out."""
        self._pthLocation = pthLocation
        self._lckGuard = threading.RLock()
        self._dicDays: dict[str, dict[str, float]] = {}
        self._lstBreaks: list[Break] = []
        self._lstDone: list[Done] = []
        self.strNow = OFF
        self._dblLast = self._dblKept = 0.0
        self._blnFirst = True
        self._read()

    def _read(self) -> None:
        """Takes over what is in the file."""
        varRead = read_json(self._pthLocation)
        if not isinstance(varRead, dict):
            return
        varDays = varRead.get("days")
        for strDay, varDay in varDays.items() if isinstance(varDays, dict) else ():
            with contextlib.suppress(ValueError, TypeError, AttributeError):
                date.fromisoformat(strDay)
                self._dicDays[strDay] = {str(strName): max(0.0, float(varOne)) for strName, varOne in varDay.items()}
        for strName, typRow, lstRows in (("breaks", Break, self._lstBreaks), ("done", Done, self._lstDone)):
            for varRow in varRead.get(strName) or ():
                with contextlib.suppress(ValueError, TypeError):
                    lstRows.append(from_row(typRow, varRow))
        if varRead.get("now") in TIMES and isinstance(varRead.get("last"), int | float):
            self.strNow, self._dblLast = varRead["now"], float(varRead["last"])

    def keep(self) -> None:
        """Writes the file."""
        with self._lckGuard, contextlib.suppress(OSError):
            for strOld in sorted(self._dicDays)[:-DAYS_KEPT]:
                del self._dicDays[strOld]
            del self._lstBreaks[ROWS_KEPT:], self._lstDone[ROWS_KEPT:]
            dicDays = {
                strDay: {strName: round(dblOne, 1) for strName, dblOne in dicDay.items()}
                for strDay, dicDay in self._dicDays.items()
            }
            dicAll = {"now": self.strNow, "last": self._dblLast, "days": dicDays}
            dicAll |= {"breaks": [to_row(objOne) for objOne in self._lstBreaks]}
            write_json(self._pthLocation, dicAll | {"done": [to_row(objOne) for objOne in self._lstDone]})

    def _add(self, strName: str, dblFrom: float, dblTo: float) -> None:
        """Adds a stretch of time to its days."""
        for strDay, dblPart in _by_day(dblFrom, dblTo):
            dicDay = self._dicDays.setdefault(strDay, {})
            dicDay[strName] = dicDay.get(strName, 0.0) + dblPart

    def note(self, dblNow: float, strSeen: str, *, dblStarted: float = 0.0, strWhy: str = "") -> None:
        """Takes one look at the server. ``dblStarted`` is when it began to run."""
        with self._lckGuard:
            strBefore, dblLast, blnFirst = self.strNow, self._dblLast, self._blnFirst
            self.strNow, self._dblLast, self._blnFirst = _next(strBefore, strSeen), dblNow, False
            if dblLast and strBefore != OFF:
                if dblNow - dblLast <= LONGEST:
                    self._add(strBefore, dblLast, dblNow)
                else:
                    # A server that began to run before the app was closed has run all the time.
                    dblRan = max(dblLast, dblStarted) if blnFirst and strSeen == UP and dblStarted else dblNow
                    self._add(UNKNOWN, dblLast, dblRan)
                    self._add(UP, dblRan, dblNow)
            if self.strNow == BROKEN and strBefore != BROKEN:
                self._lstBreaks.insert(0, Break(dblNow, 0.0, strWhy))
            elif strBefore == BROKEN and self.strNow != BROKEN and self._lstBreaks:
                self._lstBreaks[0].dblTo = dblNow
            if self.strNow != strBefore or not 0 <= dblNow - self._dblKept < KEEP_EVERY:
                self._dblKept = dblNow
                self.keep()

    def hear(self, objEvent: Event) -> None:
        """Counts what happened, and takes over what the crash detective found out."""
        with self._lckGuard:
            if objEvent.strKind in COUNTED:
                dicDay = self._dicDays.setdefault(date.fromtimestamp(objEvent.dblAt).isoformat(), {})
                strName = COUNTED[Kind(objEvent.strKind)]
                dicDay[strName] = dicDay.get(strName, 0) + 1
            elif objEvent.strKind in DONE and objEvent.strTitle != NOTHING_DONE:
                self._lstDone.insert(0, Done(objEvent.dblAt, objEvent.strTitle, objEvent.strDetail))
            elif (
                objEvent.strKind == Kind.CRASH_REASON
                and self._lstBreaks
                and objEvent.dblAt - self._lstBreaks[0].dblFrom < REASON
            ):
                self._lstBreaks[0].strWhy = objEvent.strTitle

    # What is shown

    @property
    def last_break(self) -> float:
        """When the server was last gone without being asked. 0 when that never happened."""
        return self._lstBreaks[0].dblFrom if self._lstBreaks else 0.0

    def _day(self, strDay: str) -> dict[str, Any]:
        """One day, also one without anything."""
        dicDay = self._dicDays.get(strDay, {})
        return {"day": strDay, **{strName: dicDay.get(strName, 0) for strName in (*TIMES, *COUNTED.values())}}

    def lately(self, intDays: int) -> list[dict[str, Any]]:
        """The last days, today at the end."""
        with self._lckGuard:
            return [self._day((date.today() - timedelta(days=intBack)).isoformat()) for intBack in reversed(range(intDays))]

    def months(self) -> list[str]:
        """The months there is something about, the newest first. This month is always one of them."""
        with self._lckGuard:
            return sorted({date.today().isoformat()[:7], *(strDay[:7] for strDay in self._dicDays)}, reverse=True)

    def month(self, strMonth: str, dblPromise: float = 0.0) -> dict[str, Any]:
        """The report of a month."""
        dtmFirst = datetime.fromisoformat(f"{strMonth}-01")
        dtmNext = (dtmFirst + timedelta(days=32)).replace(day=1)
        dblFirst, dblEnd = dtmFirst.timestamp(), dtmNext.timestamp()
        with self._lckGuard:
            lstDays = [
                self._day((dtmFirst + timedelta(days=intDay)).date().isoformat())
                for intDay in range((dtmNext - dtmFirst).days)
            ]
            dicSum = {strName: sum(dicDay[strName] for dicDay in lstDays) for strName in (*TIMES, *COUNTED.values())}
            return {
                "month": strMonth,
                "days": lstDays,
                **dicSum,
                "share": share(dicSum),
                "promise": dblPromise,
                "owed": owed(dicSum, dblPromise) if dblPromise else 0.0,
                "breaks": [
                    {"from": objOne.dblFrom, "to": objOne.dblTo, "why": objOne.strWhy}
                    for objOne in self._lstBreaks
                    if objOne.dblFrom < dblEnd and (not objOne.dblTo or objOne.dblTo > dblFirst)
                ],
                "done": [
                    {"at": objOne.dblAt, "title": objOne.strTitle, "detail": objOne.strDetail}
                    for objOne in self._lstDone
                    if dblFirst <= objOne.dblAt < dblEnd
                ],
            }
