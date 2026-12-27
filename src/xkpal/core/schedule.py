"""Works out when the next restart or backup is due. Pure functions, easy to test."""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import datetime, timedelta

from .settings import WEEKDAYS, RestartSettings


def parse_time(strText: str) -> tuple[int, int] | None:
    """Reads a time such as 06:30, or None when it is not one."""
    mchFound = re.fullmatch(r"\s*([01]?\d|2[0-3]):([0-5]\d)\s*", strText)
    return (int(mchFound[1]), int(mchFound[2])) if mchFound else None


def next_daily(dtmNow: datetime, itrTimes: Iterable[str], itrDays: Iterable[str]) -> datetime | None:
    """The next chosen time on a chosen day."""
    lstSlots = sorted({tupSlot for strText in itrTimes if (tupSlot := parse_time(strText))})
    setAllowed = {WEEKDAYS.index(strDay) for strDay in itrDays if strDay in WEEKDAYS}
    if not lstSlots or not setAllowed:
        return None
    for intOffset in range(8):
        dtmDay = dtmNow.date() + timedelta(days=intOffset)
        if dtmDay.weekday() not in setAllowed:
            continue
        for intHour, intMinute in lstSlots:
            dtmMoment = datetime(dtmDay.year, dtmDay.month, dtmDay.day, intHour, intMinute)
            if dtmMoment > dtmNow:
                return dtmMoment
    return None


def next_restart(objSettings: RestartSettings, dtmNow: datetime, dtmStarted: datetime | None) -> datetime | None:
    """The moment the server should go down. Only counts while it is running."""
    if dtmStarted is None:
        return None
    if objSettings.strMode == "interval":
        return dtmStarted + timedelta(hours=objSettings.dblEveryHours)
    return next_daily(dtmNow, objSettings.lstTimes, objSettings.lstDays)


def warning_marks(intSeconds: int) -> list[int]:
    """Seconds left at which players are told, longest first."""
    lstMarks = [3600, 1800, 900, 600, 300, 180, 120, 60, 30, 10, 5]
    lstResult = [intMark for intMark in lstMarks if intMark < intSeconds]
    return [intSeconds, *lstResult] if intSeconds > 0 else []
