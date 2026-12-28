"""Works out when the next restart or backup is due. Pure functions, easy to test."""

from __future__ import annotations

import re
from collections.abc import Iterable
from datetime import date, datetime, timedelta

from . import text
from .settings import WEEKDAYS, PlanSettings, RestartSettings

# What each thing is called. The page and the event log use the same words.
TITLES = {
    "restart": "Restart",
    "start": "Start the server",
    "stop": "Stop the server",
    "update": "Update Palworld",
    "files": "Check the server's files",
    "save": "Save the world",
    "backup": "Back up",
    "say": "Send a message",
    "preset": "Change the world settings",
    "command": "Run a command",
}
# These close the server, so the players are warned.
CLOSING = frozenset({"restart", "stop", "update", "files", "preset"})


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


def moment_of(objPlan: PlanSettings) -> datetime | None:
    """The date and time of something that happens once, or None when one of them is not readable."""
    tupTime = parse_time(objPlan.strTime)
    try:
        dtmDay = date.fromisoformat(objPlan.strDate.strip())
    except ValueError:
        return None
    return datetime(dtmDay.year, dtmDay.month, dtmDay.day, *tupTime) if tupTime else None


def next_plan(objPlan: PlanSettings, dblFrom: float) -> float | None:
    """When something in the timetable is due for the first time after this moment. None when it never is again."""
    if objPlan.strWhen == "every":
        return dblFrom + objPlan.intEveryMinutes * 60
    if objPlan.strWhen == "once":
        dtmDue = moment_of(objPlan)
        return dtmDue.timestamp() if dtmDue and dtmDue.timestamp() > dblFrom else None
    dtmDue = next_daily(datetime.fromtimestamp(dblFrom), [objPlan.strTime], objPlan.lstDays)
    return dtmDue.timestamp() if dtmDue else None


def title_of(objPlan: PlanSettings) -> str:
    """What an entry does, with its message, command or preset."""
    strTitle = TITLES[objPlan.strDo]
    return (
        f"{strTitle}: {objPlan.strText}" if objPlan.strText and objPlan.strDo in ("say", "command", "preset") else strTitle
    )


def every(dblSeconds: float) -> str:
    """How often something happens, such as 'Every hour' or 'Every 2 hours'."""
    strLong = text.duration(dblSeconds)
    strOne = strLong.removeprefix("1 ")
    return f"Every {strLong if ' ' in strOne else strOne}"


def plan_words(objPlan: PlanSettings) -> str:
    """When something in the timetable happens, such as 'Every day, 4:00 AM' or 'Every 2 hours'."""
    if objPlan.strWhen == "every":
        return every(objPlan.intEveryMinutes * 60)
    tupTime = parse_time(objPlan.strTime)
    strTime = text.clock(datetime(2000, 1, 1, *tupTime)) if tupTime else objPlan.strTime
    if objPlan.strWhen == "once":
        dtmDue = moment_of(objPlan)
        return f"{dtmDue.strftime('%b')} {dtmDue.day}, {dtmDue.year}, {strTime}" if dtmDue else "Never"
    lstDays = [strDay for strDay in WEEKDAYS if strDay in objPlan.lstDays]
    if len(lstDays) == len(WEEKDAYS):
        return f"Every day, {strTime}"
    return f"{', '.join(lstDays)}, {strTime}" if lstDays else "Never"


def warning_marks(intSeconds: int) -> list[int]:
    """Seconds left at which players are told, longest first."""
    lstMarks = [3600, 1800, 900, 600, 300, 180, 120, 60, 30, 10, 5]
    lstResult = [intMark for intMark in lstMarks if intMark < intSeconds]
    return [intSeconds, *lstResult] if intSeconds > 0 else []
