"""When people play: how many are usually here at each hour of the week, and how many came on each day.

Only hours in which the server could be seen count, so a night with the server off does not look like a quiet one. Older
weeks count for less and less, so new habits show after a while. No names are kept here.
"""

from __future__ import annotations

import contextlib
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from typing import Any

from .files import read_json, write_json

DAYS, HOURS = 7, 24
SLOTS = DAYS * HOURS
WEEK = 7 * 86400.0
# A week ago counts for this much of today.
FADES = 0.85
# Two readings further apart than this have a gap between them that nobody watched.
LONGEST = 120.0
# Seconds an hour of the week has to be watched before it says anything.
ENOUGH = 600.0
# How many different hours of the day have to be known before one of them can be called the quiet one.
KNOWN = 18
# Of so many days it is remembered how many came.
KEPT = 400


def slot(dblAt: float) -> int:
    """The place of a moment in the week: Monday at midnight is the first one."""
    dtmAt = datetime.fromtimestamp(dblAt)
    return dtmAt.weekday() * HOURS + dtmAt.hour


def _zeros() -> list[float]:
    """An empty week."""
    return [0.0] * SLOTS


@dataclass(slots=True)
class BusyHours:
    """The seconds each hour of the week was watched, and the seconds that players spent in it."""

    lstSeen: list[float] = field(default_factory=_zeros)
    lstPlayed: list[float] = field(default_factory=_zeros)
    # The last reading, and the last time everything was made to count for less.
    dblLast: float = 0.0
    dblFaded: float = 0.0
    # Of each day, such as 2026-12-31: the players who came, how many of them for the first time, and lines in the chat.
    # A day without the server is not in it.
    dicDays: dict[str, list[int]] = field(default_factory=dict)

    def note(self, dblNow: float, intPlayers: int) -> None:
        """Takes one reading of how many players are here."""
        dblPassed, self.dblLast = dblNow - self.dblLast, dblNow
        self._fade(dblNow)
        if 0 < dblPassed <= LONGEST:
            intSlot = slot(dblNow)
            self.lstSeen[intSlot] += dblPassed
            self.lstPlayed[intSlot] += dblPassed * intPlayers

    def note_day(self, dblNow: float, intPlayers: int, intNew: int, intSaid: int) -> None:
        """Keeps how many players the day has had so far, and adds what was said since the last reading."""
        lstDay = self.dicDays.setdefault(date.fromtimestamp(dblNow).isoformat(), [0, 0, 0])
        lstDay[:] = [max(lstDay[0], intPlayers), max(lstDay[1], intNew), lstDay[2] + intSaid]
        for strOld in sorted(self.dicDays)[:-KEPT]:
            del self.dicDays[strOld]

    def _fade(self, dblNow: float) -> None:
        """Lets older weeks count for less, once a week."""
        if not self.dblFaded or self.dblFaded > dblNow:
            self.dblFaded = dblNow
        intWeeks = int((dblNow - self.dblFaded) // WEEK)
        if intWeeks:
            dblShare = FADES**intWeeks
            self.lstSeen = [dblOne * dblShare for dblOne in self.lstSeen]
            self.lstPlayed = [dblOne * dblShare for dblOne in self.lstPlayed]
            self.dblFaded += intWeeks * WEEK

    def usual(self) -> list[float | None]:
        """How many players there usually are at each hour of the week. None where too little is known."""
        return [
            dblPlayed / dblSeen if dblSeen >= ENOUGH else None
            for dblSeen, dblPlayed in zip(self.lstSeen, self.lstPlayed, strict=True)
        ]

    def by_hour(self) -> list[float | None]:
        """The same for each hour of any day."""
        lstAll: list[float | None] = []
        for intHour in range(HOURS):
            dblSeen, dblPlayed = sum(self.lstSeen[intHour::HOURS]), sum(self.lstPlayed[intHour::HOURS])
            lstAll.append(dblPlayed / dblSeen if dblSeen >= ENOUGH else None)
        return lstAll

    def quiet(self) -> int | None:
        """The hour in which a restart bothers the fewest people. None while too little is known.

        Of several equal hours it is the one in the middle, as the edges of a quiet night are the least certain.
        """
        lstHours = self.by_hour()
        if sum(varOne is not None for varOne in lstHours) < KNOWN:
            return None

        def around(intHour: int) -> tuple[float, float]:
            """How busy an hour is, and how busy the ones beside it are."""
            dblBeside = sum(
                (lstHours[(intHour + intWay * intStep) % HOURS] or 0.0) / intStep
                for intStep in range(1, 7)
                for intWay in (-1, 1)
            )
            return round(lstHours[intHour] or 0.0, 2), dblBeside

        return min((intHour for intHour in range(HOURS) if lstHours[intHour] is not None), key=around)

    # The file

    def save(self, pthFile: Path) -> None:
        """Writes everything down. A tenth of a second is close enough."""
        dicRow = {
            "seen": [round(dblOne, 1) for dblOne in self.lstSeen],
            "played": [round(dblOne, 1) for dblOne in self.lstPlayed],
            "faded": self.dblFaded,
            "days": self.dicDays,
        }
        write_json(pthFile, dicRow)


def read(pthFile: Path) -> BusyHours:
    """Reads what was written down. A missing or damaged file starts anew."""
    varRow = read_json(pthFile)
    dicRow: dict[str, Any] = varRow if isinstance(varRow, dict) else {}
    lstSeen, lstPlayed, varFaded = dicRow.get("seen"), dicRow.get("played"), dicRow.get("faded")
    dicDays = _days(dicRow.get("days"))
    if not _week(lstSeen) or not _week(lstPlayed) or not isinstance(varFaded, int | float):
        return BusyHours(dicDays=dicDays)
    return BusyHours(
        [float(varOne) for varOne in lstSeen],
        [float(varOne) for varOne in lstPlayed],
        dblFaded=float(varFaded),
        dicDays=dicDays,
    )


def _days(varDays: Any) -> dict[str, list[int]]:
    """The days that were written down. A damaged one is left out."""
    dicGood: dict[str, list[int]] = {}
    for strDay, varDay in varDays.items() if isinstance(varDays, dict) else ():
        with contextlib.suppress(ValueError):
            date.fromisoformat(strDay)
            if isinstance(varDay, list) and len(varDay) == 3 and all(isinstance(varOne, int) for varOne in varDay):
                dicGood[strDay] = varDay
    return dicGood


def _week(varList: Any) -> bool:
    """Says if a list holds one number for each hour of a week."""
    return (
        isinstance(varList, list)
        and len(varList) == SLOTS
        and all(isinstance(varOne, int | float) and 0 <= varOne < 1e12 for varOne in varList)
    )
